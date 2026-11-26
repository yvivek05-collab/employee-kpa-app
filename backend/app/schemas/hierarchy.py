from pydantic import Field, field_validator
from app.schemas.foundation import Input


class ResponsibilityInput(Input):
    id: str = Field(min_length=1, max_length=36)
    text: str = Field(min_length=1, max_length=2000)
    kpa_ids: list[str] = Field(default_factory=list, max_length=100)

    @field_validator('text')
    @classmethod
    def meaningful(cls, value):
        if not value.strip():
            raise ValueError('Responsibility cannot be blank')
        return value.strip()


class PersonInput(Input):
    employee_id: str
    manager_id: str | None = None
    secondary_manager_id: str | None = None
    node_id: str | None = None
    department_id: str | None = None
    designation_id: str | None = None
    position: str = Field(min_length=1, max_length=160)
    remarks: str | None = Field(default=None, max_length=2000)
    project_ids: list[str] = Field(default_factory=list, max_length=100)
    responsibilities: list[ResponsibilityInput] = Field(default_factory=list, max_length=100)


class HierarchyInput(Input):
    version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=2000)
    people: list[PersonInput] = Field(max_length=5000)
