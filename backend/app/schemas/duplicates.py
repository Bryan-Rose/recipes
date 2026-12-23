from pydantic import BaseModel, ConfigDict

from app.schemas.fields import DbId, Name
from app.schemas.lookup import LookupRead
from app.schemas.recipes import RecipeIngredientRead


class DuplicateRow(LookupRead):
    recipe_count: int


class DuplicateGroup(BaseModel):
    """Names that look like the same thing, most used first."""

    rows: list[DuplicateRow]


class DuplicateMerge(BaseModel):
    keep_id: DbId
    # What to call the kept row, if not keep_id's name. A name another row matches merges the group into that row.
    keep_name: Name | None = None
    merge_ids: list[DbId]
    not_same_ids: list[DbId]


class DuplicateMergeResult(BaseModel):
    kept: LookupRead
    removed_ids: list[int]


class LookupUseRecipe(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    cookbook: LookupRead | None
    cookbook_page: int | None


class LookupUse(BaseModel):
    """A recipe line that names a lookup row."""

    model_config = ConfigDict(from_attributes=True)

    recipe: LookupUseRecipe
    line: RecipeIngredientRead
