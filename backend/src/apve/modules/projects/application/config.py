from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from apve.shared_kernel.contracts import CreativePlan


class ProjectMissing(LookupError):
    """The selected project does not exist."""


class ProjectConflict(ValueError):
    """The project has changed, has active work, or cannot use a requested artifact."""


class ProjectSkin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset: Literal["graphite", "midnight", "plum"]
    accent: str = Field(pattern=r"^#[A-Fa-f0-9]{6}$")


class ProjectConfigSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: CreativePlan | None
    draft_voice_profile_id: str | None = Field(
        default=None, alias="draftVoiceProfileId", min_length=1, max_length=128
    )
    skin: ProjectSkin | None


class ProjectConfigWrite(ProjectConfigSnapshot):
    expected_revision: int = Field(alias="expectedRevision", ge=0, lt=2_147_483_647, strict=True)

    def snapshot(self) -> dict[str, object]:
        return self.model_dump(
            mode="json", by_alias=True, exclude_unset=True, exclude={"expected_revision"}
        )


class ProjectConfigView(ProjectConfigSnapshot):
    revision: int
    updated_at: datetime | None = Field(serialization_alias="updatedAt")
