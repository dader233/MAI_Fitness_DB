from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, PastDate, StringConstraints

from app.db.constants import INTEGER_MAX

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Phone = Annotated[str, StringConstraints(
    strip_whitespace=True, max_length=30, pattern=r"^\+?[0-9 ()-]*[0-9][0-9 ()-]*$"
)]
Email = Annotated[str, StringConstraints(
    strip_whitespace=True, max_length=255, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$"
)]
Measurement = Annotated[Decimal, Field(gt=0, max_digits=5, decimal_places=2)]
Price = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
PositiveInteger = Annotated[int, Field(gt=0, le=INTEGER_MAX)]


class ClientInput(BaseModel):
    first_name: Name
    last_name: Name
    birth_date: PastDate | None = None
    phone: Phone
    email: Email | None = None


class Client(BaseModel):
    client_id: int
    first_name: str
    last_name: str
    birth_date: date | None
    phone: str
    email: str | None
    registered_at: datetime


class ProfileInput(BaseModel):
    height: Measurement | None = None
    weight: Measurement | None = None
    fitness_goal: str | None = Field(default=None, max_length=255)
    fitness_level: str | None = Field(default=None, max_length=30)


class Profile(BaseModel):
    client_id: int
    height: Decimal | None
    weight: Decimal | None
    fitness_goal: str | None
    fitness_level: str | None
    updated_at: datetime


class PlanInput(BaseModel):
    name: Name
    description: str | None = None
    price: Price
    duration_days: PositiveInteger
    visit_limit: PositiveInteger | None = None


class Plan(BaseModel):
    plan_id: int
    name: str
    description: str | None
    price: Decimal
    duration_days: int
    visit_limit: int | None
    is_active: bool
