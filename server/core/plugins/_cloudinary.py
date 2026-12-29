import hashlib
import io
import re
from uuid import UUID, uuid4

import cloudinary
import cloudinary.uploader

from core.settings import SETTINGS


cloudinary.config(
    cloud_name=SETTINGS.CLOUDINARY_CLOUD_NAME,
    api_key=SETTINGS.CLOUDINARY_API_KEY,
    api_secret=SETTINGS.CLOUDINARY_API_SECRET,
    secure=True,
)


def _upload_response(result: dict) -> dict:
    return {
        "public_id": result["public_id"],
        "url": result["secure_url"],
        "format": result["format"],
        "resource_type": result["resource_type"],
    }


# Preserve these internal helpers for existing avatar/other server-side flows.
def upload_file(file, folder="voterme_uploads"):
    result = cloudinary.uploader.upload(
        io.BytesIO(file),
        folder=folder,
        resource_type="auto",
    )
    return _upload_response(result)


def delete_file(public_id, resource_type="image"):
    return cloudinary.uploader.destroy(
        public_id,
        resource_type=resource_type,
    )


def _owner_prefix(owner_id: UUID | str) -> str:
    # This digest is a stable namespace, not an authentication credential.
    canonical_id = UUID(str(owner_id))
    owner_namespace = hashlib.sha256(
        b"voterme-upload-owner-v1:" + canonical_id.bytes
    ).hexdigest()
    return f"voterme_uploads/owned/{owner_namespace}"


def is_owned_upload(public_id: str, owner_id: UUID | str) -> bool:
    prefix = re.escape(_owner_prefix(owner_id))
    return re.fullmatch(
        rf"{prefix}/[0-9a-f]{{32}}",
        public_id,
    ) is not None


def upload_owned_image(file: bytes, *, owner_id: UUID | str) -> dict:
    # Set the full public ID explicitly. A Cloudinary folder alone is
    # not guaranteed to be part of the public ID in dynamic-folder mode.
    public_id = f"{_owner_prefix(owner_id)}/{uuid4().hex}"

    result = cloudinary.uploader.upload(
        io.BytesIO(file),
        public_id=public_id,
        resource_type="image",
        type="upload",
        overwrite=False,
        allowed_formats=["jpg", "jpeg", "png", "webp"],
    )

    # Fail closed if an upload preset unexpectedly changes the public ID.
    if result.get("public_id") != public_id:
        raise RuntimeError("Cloudinary returned an unexpected public ID")

    if result.get("resource_type") != "image":
        raise RuntimeError("Cloudinary returned an unexpected resource type")

    return _upload_response(result)


def delete_owned_image(public_id: str, *, owner_id: UUID | str) -> dict:
    if not is_owned_upload(public_id, owner_id):
        raise PermissionError("Asset is outside the caller's upload namespace")

    return cloudinary.uploader.destroy(
        public_id,
        resource_type="image",
        type="upload",
        invalidate=True,
    )
