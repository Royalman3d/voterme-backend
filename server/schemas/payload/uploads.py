from typing import Literal

from pydantic import BaseModel, HttpUrl


class UploadImageData(BaseModel):
    url: HttpUrl
    public_id: str
    format: Literal["jpg", "jpeg", "png", "webp"]
    resource_type: Literal["image"]


class UploadImageResponse(BaseModel):
    message: str
    data: UploadImageData


class DeleteImageData(BaseModel):
    result: Literal["ok"]


class DeleteImageResponse(BaseModel):
    message: str
    data: DeleteImageData
