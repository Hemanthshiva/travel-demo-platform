"""Request and response models for the booking chat assistant."""

from typing import Annotated, ClassVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .booking import BookingResponse, StrictRequest


class ChatRequest(StrictRequest):
    """A single user message sent to the booking chat assistant."""

    message: Annotated[str, Field(min_length=1, max_length=500)]

    @model_validator(mode="after")
    def normalize_message(self) -> ChatRequest:
        """Strip surrounding whitespace and reject blank messages."""
        self.message = self.message.strip()
        if not self.message:
            raise ValueError("Message must not be blank.")
        return self


class ChatResponse(BaseModel):
    """Assistant reply plus optional structured booking results."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    reply: str = Field(min_length=1)
    bookings: list[BookingResponse] | None = None
