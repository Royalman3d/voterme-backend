import logging

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from starlette.concurrency import run_in_threadpool

from utils.constants import ALLOWED_TYPES, MAX_IMAGE_BYTES
from utils.helpers import detect_image_type
from core.dependencies.auth import AuthContext, get_required_auth_context
from core.handler._http import auth_required
from core.plugins._cloudinary import delete_owned_image, upload_owned_image
from core.security.limit import limiter
from schemas.payload.uploads import UploadImageResponse, DeleteImageResponse


logger = logging.getLogger(__name__)

UtilityRouter = APIRouter(prefix="/utility", tags=["Utility"])

@UtilityRouter.post("/uploads", response_model=UploadImageResponse)
@limiter.limit("10/minute")
async def upload_image(
    request: Request,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(get_required_auth_context),
):
    try:
        owner_id = auth_required(ctx)

        if file.content_type not in ALLOWED_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported image format",
            )

        # Read at most the limit plus one byte, instead of loading the
        # arbitrary-length uploaded file into application memory.
        contents = await file.read(MAX_IMAGE_BYTES + 1)

        if not contents:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Image is empty",
            )

        if len(contents) > MAX_IMAGE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Image must be 5 MB or smaller",
            )

        if detect_image_type(contents) != file.content_type:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or mismatched image format",
            )

        result = await run_in_threadpool(
            upload_owned_image,
            contents,
            owner_id=owner_id,
        )

        return {
            "message": "Image uploaded successfully",
            "data": result,
        }

    except HTTPException:
        raise

    except Exception as exc:
        logger.warning(
            "Cloudinary image upload failed (%s)",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Image upload failed",
        ) from exc

    finally:
        await file.close()


@UtilityRouter.delete("/uploads/{public_id:path}", response_model=DeleteImageResponse)
async def delete_image(
    public_id: str,
    ctx: AuthContext = Depends(get_required_auth_context),
):
    owner_id = auth_required(ctx)

    try:
        result = await run_in_threadpool(
            delete_owned_image,
            public_id,
            owner_id=owner_id,
        )

        outcome = result.get("result") if isinstance(result, dict) else None

        if outcome == "not found":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Image not found",
            )

        if outcome != "ok":
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Image deletion failed",
            )

        return {
            "message": "Image deleted successfully",
            "data": result,
        }

    except PermissionError:
        # Do not disclose whether another user's asset exists.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Image not found",
        ) from None

    except HTTPException:
        raise

    except Exception as exc:
        logger.warning(
            "Cloudinary image deletion failed (%s)",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Image deletion failed",
        ) from exc
