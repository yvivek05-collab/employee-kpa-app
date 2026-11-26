from datetime import date
from decimal import Decimal
from typing import Literal
from pydantic import Field, model_validator
from app.schemas.foundation import Input


class MasterInput(Input):
    code: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=160)
    is_active: bool = True
    is_closed: bool = False
    level_order: int = Field(default=1, ge=0, le=1000)
    icon: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=4000)


class ProjectInput(Input):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    short_name: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=10000)
    project_type: str | None = Field(default=None, max_length=80)
    category_id: str | None = None
    status_id: str
    plant_id: str | None = None
    department_id: str | None = None
    manager_id: str | None = None
    head_id: str | None = None
    start_date: date | None = None
    planned_completion_date: date | None = None
    actual_completion_date: date | None = None
    project_value: Decimal | None = Field(
        default=None, ge=0, max_digits=18, decimal_places=2
    )
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    customer: str | None = Field(default=None, max_length=160)
    contractor: str | None = Field(default=None, max_length=160)
    priority: str = Field(default="Normal", max_length=30)
    remarks: str | None = Field(default=None, max_length=4000)
    # EPC / BOM require CAPEX (project_value); COM does not. Omitted = keep the stored type.
    contract_type: Literal["EPC", "BOM", "COM"] | None = None
    is_active: bool = True
    version: int | None = None
    reason: str = Field(min_length=3, max_length=2000)

    @model_validator(mode="after")
    def dates(self):
        for end in [self.planned_completion_date, self.actual_completion_date]:
            if end and self.start_date and end < self.start_date:
                raise ValueError("Completion date cannot precede start date")
        if self.contract_type in ("EPC", "BOM") and self.project_value is None:
            raise ValueError(f"CAPEX is required for {self.contract_type} contracts")
        return self


class AssignmentInput(Input):
    employee_id: str
    project_id: str
    role_id: str
    responsibility: str | None = Field(default=None, max_length=4000)
    allocation_percentage: Decimal = Field(default=Decimal("0"), ge=0, le=100, decimal_places=2)
    primary_project: bool = False
    reporting_officer_id: str | None = None
    manager_id: str | None = None
    effective_from: date
    effective_to: date | None = None
    remarks: str | None = Field(default=None, max_length=4000)
    reason: str = Field(min_length=3, max_length=2000)

    @model_validator(mode="after")
    def dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("End date cannot precede start date")
        return self


class AssignmentChange(Input):
    version: int = Field(ge=1)
    effective_date: date
    reason: str = Field(min_length=3, max_length=2000)
    replacement: AssignmentInput | None = None


class PolicyInput(Input):
    allocation_cap: Decimal | None = Field(
        default=None, gt=0, le=10000, decimal_places=2
    )


class VersionInput(Input):
    effective_from: date
    reason: str = Field(min_length=3, max_length=2000)
    source_id: str | None = None
    head_employee_id: str | None = None
    approval_required: bool = True


class StructureAction(Input):
    version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=2000)


class DatedInput(Input):
    effective_from: date
    effective_to: date | None = None

    @model_validator(mode="after")
    def dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("End date cannot precede start date")
        return self


class NodeInput(DatedInput):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    type_id: str
    parent_id: str | None = None
    head_id: str | None = None
    description: str | None = Field(default=None, max_length=4000)
    display_order: int = Field(default=0, ge=0)
    is_active: bool = True
    version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=2000)


class PositionInput(DatedInput):
    node_id: str
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    reports_to_id: str | None = None
    designation_id: str | None = None
    grade_id: str | None = None
    position_type: str = Field(default="Other", max_length=80)
    sanctioned_strength: int = Field(default=1, ge=1, le=10000)
    is_active: bool = True
    version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=2000)


class PositionAssignmentInput(DatedInput):
    position_id: str
    employee_id: str
    assignment_type: Literal["Primary", "Additional Charge"] = "Primary"
    order_reference: str | None = Field(default=None, max_length=160)
    remarks: str | None = Field(default=None, max_length=4000)
    version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=2000)


class ReportingInput(DatedInput):
    employee_id: str
    manager_id: str
    relationship_type: Literal[
        "REPORTING_OFFICER",
        "REVIEWING_OFFICER",
        "FUNCTIONAL_MANAGER",
        "PROJECT_MANAGER",
        "DEPARTMENT_HEAD",
    ]
    is_primary: bool = True
    version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=2000)
