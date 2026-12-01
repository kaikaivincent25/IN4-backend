from datetime import datetime

from app.db.schemas.common import ResponseSchema


class UserPublic(ResponseSchema):
    id: int
    email: str
    first_name: str | None
    last_name: str | None
    profile_image: str | None = None
    is_provider: bool
    is_email_verified: bool = False
    # Keep the public contract backwards-compatible for older clients that
    # do not send staff metadata. ORM responses still populate the real value.
    is_staff: bool = False
    created_at: datetime


class UserRead(UserPublic):
    is_consumer: bool
    updated_at: datetime
