"""REST endpoint for saving contact messages and species requests."""

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_csrf
from app.core.database import get_db
from app.models.contact import ContactMessage
from app.schemas.auth import MessageResponse

router = APIRouter(prefix="/contact", tags=["contact"])


class ContactCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    message: str = Field(..., min_length=10, max_length=3000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Please enter your name.")
        return cleaned


@router.post(
    "",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Submit a question or species request",
)
async def submit_contact_message(
    payload: ContactCreateRequest,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Persist a user inquiry cleanly in the database."""
    entry = ContactMessage(
        name=payload.name,
        email=str(payload.email).strip().lower(),
        message=payload.message.strip(),
    )
    db.add(entry)
    await db.commit()
    return MessageResponse(
        message="Thank you! Your message has been received by the FLORACARE team."
    )
