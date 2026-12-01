"""The subject-selection request (API contract approved 1 Dec 2026)."""

from typing import Literal, Self

from pydantic import BaseModel, model_validator


class Profile(BaseModel):
    """A hypothetical student, checked before they exist in the school."""

    grade: int
    residency: Literal["SC", "PR", "International"]
    mtl_status: Literal["MTL", "MTL-in-lieu", "Exempt", "Not applicable"]
    home_language: str | None = None


class SelectionRequest(BaseModel):
    student_id: str | None = None
    student: Profile | None = None
    programme: str
    # Keyed by the curriculum's slot names (e.g. "Additional Language", "Options"), with
    # course codes as values. "EAL": true means EAL in place of the subjects it replaces.
    choices: dict[str, str | list[str] | bool | None] = {}

    @model_validator(mode="after")
    def one_student(self) -> Self:
        if (self.student_id is None) == (self.student is None):
            raise ValueError("Give exactly one of student_id (an existing student) or student")
        return self

    def chosen_codes(self) -> list[str]:
        codes: list[str] = []
        for value in self.choices.values():
            if isinstance(value, str):
                codes.append(value)
            elif isinstance(value, list):
                codes += value
        return codes

    @property
    def eal(self) -> bool:
        return self.choices.get("EAL") is True
