
"""
Doctor data schema for WarangalEye Agent.
"""

from typing import Literal
from pydantic import BaseModel, Field, model_validator


class Evidence(BaseModel):
    """A data value with its supporting source or provenance note."""

    value: str = "Not available"

    source_url: str | None = None

    source_note: str | None = None

    confidence: Literal["high", "medium", "low"] = "low"

    @model_validator(mode="after")
    def check_source(self):
        """Require a source URL or provenance note for available values."""

        if (
            self.value != "Not available"
            and not self.source_url
            and not self.source_note
        ):
            raise ValueError(
                "Available information must have a source URL "
                "or provenance note."
            )

        return self


class Doctor(BaseModel):
    """Structured information about an ophthalmologist."""

    name: Evidence = Field(default_factory=Evidence)

    specialization: Evidence = Field(default_factory=Evidence)

    experience: Evidence = Field(default_factory=Evidence)

    consultation_timings: Evidence | None = Field(default_factory=Evidence)

    # Evidence confirming the doctor's association with a hospital.
    hospital_association: Evidence = Field(default_factory=Evidence)

    source_urls: list[str] = Field(default_factory=list)
