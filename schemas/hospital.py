
"""
Hospital data schema for WarangalEye Agent.
"""

from pydantic import BaseModel, Field

from schemas.doctor import Doctor, Evidence


class Hospital(BaseModel):
    """Structured information about an eye hospital."""

    hospital_name: Evidence = Field(default_factory=Evidence)

    address: Evidence = Field(default_factory=Evidence)

    contact_number: Evidence = Field(default_factory=Evidence)

    working_hours: Evidence = Field(default_factory=Evidence)

    website: Evidence = Field(default_factory=Evidence)

    facilities: list[Evidence] = Field(default_factory=list)

    doctors: list[Doctor] = Field(default_factory=list)

    source_urls: list[str] = Field(default_factory=list)

    last_verified: str = "Not available"
