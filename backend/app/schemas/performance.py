from datetime import date
from typing import Literal
from pydantic import Field, model_validator
from app.schemas.foundation import Input


class BusinessMasterInput(Input):
    code: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    is_active: bool = True
    version: int | None = None


class UnitInput(Input):
    code: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=160)
    value_type: Literal["Number", "Text", "Date", "Yes/No"] = "Number"
    aggregation: Literal["Sum", "Average", "Latest"] = "Sum"
    is_active: bool = True
    version: int | None = None

    @model_validator(mode="after")
    def compatible(self):
        if self.value_type != "Number" and self.aggregation != "Latest":
            raise ValueError(
                "Text, Date and Yes/No units must use Latest annual aggregation"
            )
        return self


class KpaInput(BusinessMasterInput):
    darpan_dept_code: str | None = Field(default=None, max_length=40)
    darpan_dept_name: str | None = Field(default=None, max_length=160)
    unit_id: str
    evidence_required: bool = True
    project_wise: bool = False
    assign_to_pm: bool = False
    pm_scope: Literal["ongoing", "selected"] = "ongoing"
    category: Literal["Planning", "Monitoring", "CAPEX", "Safety", "Contract", "Other"] = "Other"
    financial_year: str | None = Field(default=None, max_length=20)
    reporting_frequency: Literal["Monthly", "Quarterly", "Annual"] = "Monthly"
    aggregation_method: Literal["Sum", "Average", "Latest", "Ratio", "Weighted", "Manual"] | None = None


class MappingInput(Input):
    role_id: str
    kpa_id: str
    is_active: bool = True
    version: int | None = None


class RoleAssignmentInput(Input):
    employee_id: str
    role_id: str
    project_id: str | None = None
    effective_from: date
    effective_to: date | None = None
    reason: str = Field(min_length=3, max_length=2000)
    version: int | None = None

    @model_validator(mode="after")
    def dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("End date cannot precede start date")
        return self


class MonthlyInput(Input):
    plan_id: str
    period_id: str
    value: str = Field(min_length=1, max_length=4000)
    remarks: str | None = Field(default=None, max_length=4000)
    reason: str = Field(min_length=3, max_length=2000)
    version: int | None = None
    variance_reason: str | None = Field(default=None, max_length=4000)
    calculation_details: str | None = Field(default=None, max_length=4000)


class EvidencedMonthlyInput(MonthlyInput):
    evidence_ids: list[str] = Field(min_length=1, max_length=50)


class UploadRow(Input):
    plan_id: str
    period_id: str
    value: str = Field(min_length=1, max_length=4000)
    reason: str = Field(default="Monthly target import", min_length=3, max_length=2000)


class TargetBatch(Input):
    rows: list[UploadRow] = Field(min_length=1, max_length=500)
    token: str | None = None
