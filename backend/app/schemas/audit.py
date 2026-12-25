from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

FlagKind = Literal[
    "amount",  # another amount or unit
    "range",  # the larger amount of a range, without the range in the line's note
    "rounded",  # the nearest amount that can be stored, without the original in the notes
    "missing_line",
    "extra_line",
    "unchecked_line",
    "missing_step",
    "changed_step",
    "extra_step",
    "unchecked_method",  # a page's method without a clear end, or a source without one
]
Origin = Literal["draft", "later", "unknown"]
Status = Literal["clean", "flagged", "not_checkable"]
Reason = Literal["typed", "no_original", "photos", "missing_file", "cut_off", "no_ingredients"]


class FlagRead(BaseModel):
    """One difference between a recipe and its source."""

    model_config = ConfigDict(from_attributes=True)

    kind: FlagKind
    source: str | None = Field(description="The source's line or sentence; None when only the recipe has it.")
    recipe: str | None = Field(description="The recipe's line or sentence; None when only the source has it.")
    origin: Origin = Field(description="Whether Claude's draft already had it, or it came later; unknown without a kept draft.")


class AuditRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: Status
    reason: Reason | None = Field(description="Why the recipe is not checkable.")
    flags: list[FlagRead]
    checked: bool = Field(description="Marked as checked, and unchanged since.")
    fingerprint: str = Field(description="Send as CheckedWrite.fingerprint to mark exactly what this shows.")


class CheckedWrite(BaseModel):
    fingerprint: Annotated[str, Field(max_length=64)]


class FlaggedRecipe(BaseModel):
    id: int
    name: str
    cookbook: str | None
    import_id: int
    flag_count: int


class AuditOverview(BaseModel):
    """The recipes that have flags and aren't marked as checked, and how many the rest are."""

    flagged: list[FlaggedRecipe]
    clean: int
    checked: int
    not_checkable: int
