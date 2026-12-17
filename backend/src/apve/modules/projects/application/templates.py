from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from apve.shared_kernel.contracts import CreativePlan, TemplateProfile


class TemplateMissing(LookupError):
    pass


class TemplateConflict(ValueError):
    pass


class ProjectTemplateWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    plan: CreativePlan

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("El nombre de la plantilla está vacío")
        return clean


class ProjectTemplateUpdate(ProjectTemplateWrite):
    expected_revision: int = Field(ge=1, alias="expectedRevision")


class ProjectTemplateView(BaseModel):
    id: str
    project_id: str = Field(serialization_alias="projectId")
    name: str
    revision: int
    plan: CreativePlan
    profile: TemplateProfile | None = None
    template_issue: str | None = Field(default=None, serialization_alias="templateIssue")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")
