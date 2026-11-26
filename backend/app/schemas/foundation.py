from datetime import date
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Input):
    identifier: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    # Needed only when a Personal Number exists in more than one company.
    company: str | None = Field(default=None, max_length=30)
    # Security check, required after repeated failed sign-ins.
    captcha_token: str | None = Field(default=None, max_length=1000)
    captcha_answer: str | None = Field(default=None, max_length=20)


class OtpRequest(Input):
    identifier: str = Field(min_length=1, max_length=254)
    company: str | None = Field(default=None, max_length=30)


class OtpVerify(OtpRequest):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class EmailInput(Input):
    email: EmailStr


class ResetInput(Input):
    token: str = Field(min_length=20, max_length=256)
    password: str = Field(min_length=12, max_length=256)


class ChangePassword(Input):
    current_password: str = Field(max_length=256)
    password: str = Field(min_length=12, max_length=256)


class OrganizationInput(Input):
    code: str = Field(min_length=1, max_length=30, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=160)
    timezone: str = "Asia/Kolkata"
    is_active: bool = True
    version: int | None = None

    @field_validator("timezone")
    @classmethod
    def timezone_valid(cls, value):
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError:
            raise ValueError("Use an IANA timezone such as Asia/Kolkata")
        return value


class NodeInput(Input):
    kind: Literal["plant", "department", "section", "designation", "grade", "location"]
    code: str = Field(min_length=1, max_length=30, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=160)
    parent_id: str | None = None
    is_active: bool = True
    version: int | None = None


class EmployeeInput(Input):
    plant_employee_id: str | None = Field(default=None, max_length=40)
    employee_number: str = Field(min_length=1, max_length=40)
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    email: EmailStr | None = None
    mobile: str | None = Field(default=None, max_length=30)
    plant_id: str | None = None
    department_id: str | None = None
    section_id: str | None = None
    designation_id: str | None = None
    grade_id: str | None = None
    location_id: str | None = None
    reporting_officer_id: str | None = None
    reviewing_officer_id: str | None = None
    hr_representative_id: str | None = None
    date_of_joining: date | None = None
    status: Literal["Active", "Inactive", "Transferred", "Retired", "Separated"] = (
        "Active"
    )
    effective_from: date
    reason: str = Field(min_length=3, max_length=2000)
    version: int | None = None

    @model_validator(mode="after")
    def dates_valid(self):
        if self.date_of_joining and self.effective_from < self.date_of_joining:
            raise ValueError("Assignment cannot precede joining date")
        if self.effective_from > date.today():
            raise ValueError("Future transfers are not supported in this phase")
        return self


class CycleInput(Input):
    name: str = Field(min_length=2, max_length=100)
    start_date: date
    end_date: date
    status: Literal["Draft", "Open", "Closed", "Archived"] = "Draft"
    submission_frequency: Literal["Monthly", "Quarterly"] = "Monthly"
    deadline_day: int = Field(default=5, ge=1, le=28)
    grace_days: int = Field(default=3, ge=0, le=31)
    version: int | None = None

    @model_validator(mode="after")
    def dates_valid(self):
        if not 0 <= (self.end_date - self.start_date).days <= 731:
            raise ValueError("Cycle must be between 1 day and 2 years")
        return self


class AccountInput(Input):
    employee_id: str
    password: str | None = Field(default=None, min_length=12, max_length=256)
    role_id: str
    scope: Literal["self", "reports", "department", "organization"] = "self"


class EmployeeDetailsInput(Input):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    employee_number: str = Field(min_length=1, max_length=40)
    plant_employee_id: str | None = Field(default=None, min_length=1, max_length=40)
    reporting_officer_sail_id: str | None = Field(default=None, max_length=40)
    reviewing_officer_sail_id: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    mobile: str | None = Field(default=None, max_length=30)
    plant_id: str | None = None
    department_id: str | None = None
    section_id: str | None = None
    designation_id: str | None = None
    status: Literal["Active", "Inactive", "Transferred", "Retired", "Separated"] = "Active"
    version: int | None = None


class EmployeeDeleteInput(Input):
    version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=2000)
