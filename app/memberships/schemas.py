from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PastDate, StringConstraints

from app.db.constants import BIGINT_MAX, INTEGER_MAX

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
    model_config = ConfigDict(json_schema_extra={
        "examples": [{
            "first_name": "Иван",
            "last_name": "Петров",
            "birth_date": "1998-05-20",
            "phone": "+79990000000",
            "email": "ivan@example.test",
        }],
    })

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
    model_config = ConfigDict(json_schema_extra={
        "examples": [{
            "name": "12 посещений",
            "description": "Абонемент на два месяца",
            "price": "5000.00",
            "duration_days": 60,
            "visit_limit": 12,
        }],
    })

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


class PurchaseInput(BaseModel):
    model_config = ConfigDict(json_schema_extra={
        "examples": [{
            "client_id": 1,
            "plan_id": 1,
            "payment_method": "card",
        }],
    })

    client_id: int = Field(gt=0, le=BIGINT_MAX, examples=[1])
    plan_id: int = Field(gt=0, le=BIGINT_MAX, examples=[1])
    payment_method: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30, pattern=r"^[^\x00]+$")
    ] = Field(examples=["card"])


class Membership(BaseModel):
    membership_id: int
    client_id: int
    plan_id: int
    start_date: date
    end_date: date
    purchased_price: Decimal
    granted_visit_limit: int | None
    status: str


class Payment(BaseModel):
    payment_id: int
    membership_id: int
    amount: Decimal
    payment_date: datetime
    payment_method: str
    status: str


class Purchase(BaseModel):
    model_config = ConfigDict(json_schema_extra={
        "examples": [{
            "membership": {
                "membership_id": 1,
                "client_id": 1,
                "plan_id": 1,
                "start_date": "2026-12-05",
                "end_date": "2027-01-03",
                "purchased_price": "3500.00",
                "granted_visit_limit": 10,
                "status": "active",
            },
            "payment": {
                "payment_id": 1,
                "membership_id": 1,
                "amount": "3500.00",
                "payment_date": "2026-12-05T09:00:00Z",
                "payment_method": "card",
                "status": "succeeded",
            },
        }],
    })

    membership: Membership
    payment: Payment


class VisitInput(BaseModel):
    model_config = ConfigDict(json_schema_extra={
        "examples": [{"membership_id": 1}],
    })

    membership_id: int = Field(gt=0, le=BIGINT_MAX, examples=[1])


class Visit(BaseModel):
    visit_id: int
    membership_id: int
    check_in: datetime
    check_out: datetime | None


class CurrentMembership(BaseModel):
    client_id: int
    first_name: str
    last_name: str
    membership_id: int | None
    plan_id: int | None
    start_date: date | None
    end_date: date | None


class MembershipWithoutVisits(BaseModel):
    membership_id: int
    client_id: int
    plan_id: int
    start_date: date
    end_date: date
    status: str


class MonthlyRevenue(BaseModel):
    plan_id: int
    plan_name: str
    month: date
    revenue: Decimal
    previous_revenue: Decimal | None = Field(description="Выручка предыдущего месяца в выборке по тарифу")
    revenue_change: Decimal | None


class FrequentClient(BaseModel):
    client_id: int
    first_name: str
    last_name: str
    visit_count: int
