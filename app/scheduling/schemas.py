from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.db.constants import BIGINT_MAX, INTEGER_MAX

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Phone = Annotated[str, StringConstraints(
    strip_whitespace=True, max_length=30, pattern=r"^\+?[0-9 ()-]*[0-9][0-9 ()-]*$"
)]
Description = str | None
DbId = Annotated[int, Field(gt=0, le=BIGINT_MAX)]
PositiveInteger = Annotated[int, Field(gt=0, le=INTEGER_MAX)]
SessionStatus = Literal["scheduled", "cancelled", "completed"]
BookingStatus = Literal["confirmed", "cancelled"]


class TrainerInput(BaseModel):
    first_name: Name
    last_name: Name
    phone: Phone
    hire_date: date | None = None
    description: Description = None
    is_active: bool = True


class Trainer(BaseModel):
    trainer_id: int
    first_name: str
    last_name: str
    phone: str
    hire_date: date | None
    description: Description
    is_active: bool


class ActivityTypeInput(BaseModel):
    name: Name
    description: Description = None
    difficulty_level: Annotated[
        str | None,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=30),
    ] = None


class ActivityType(BaseModel):
    activity_type_id: int
    name: str
    description: Description
    difficulty_level: str | None


class HallInput(BaseModel):
    name: Name
    capacity: PositiveInteger
    description: Description = None
    is_active: bool = True


class Hall(BaseModel):
    hall_id: int
    name: str
    capacity: int
    description: Description
    is_active: bool


class SessionInput(BaseModel):
    model_config = ConfigDict(json_schema_extra={
        "examples": [{
            "trainer_id": 1,
            "activity_type_id": 1,
            "hall_id": 1,
            "start_time": "2026-12-10T18:00:00+03:00",
            "end_time": "2026-12-10T19:00:00+03:00",
            "max_participants": 15,
            "status": "scheduled",
        }],
    })

    trainer_id: DbId
    activity_type_id: DbId
    hall_id: DbId
    start_time: AwareDatetime
    end_time: AwareDatetime
    max_participants: PositiveInteger
    status: SessionStatus = "scheduled"

    @model_validator(mode="after")
    def validate_time_range(self):
        if self.end_time <= self.start_time:
            raise ValueError("Время окончания должно быть позже начала занятия")
        return self


class Session(BaseModel):
    session_id: int
    trainer_id: int
    activity_type_id: int
    hall_id: int
    start_time: datetime
    end_time: datetime
    max_participants: int
    status: SessionStatus


class BookingInput(BaseModel):
    model_config = ConfigDict(json_schema_extra={
        "examples": [{
            "membership_id": 1,
            "session_id": 1,
        }],
    })

    membership_id: DbId
    session_id: DbId


class Booking(BaseModel):
    booking_id: int
    membership_id: int
    session_id: int
    booked_at: datetime
    status: BookingStatus


class HallWeeklyLoad(BaseModel):
    hall_id: int
    hall_name: str
    week_start: date
    booked_places: int
    total_places: int
    load_ratio: Decimal


class TrainerRating(BaseModel):
    trainer_id: int
    trainer_name: str
    confirmed_bookings: int
    rating_place: int
