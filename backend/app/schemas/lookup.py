"""Shared shape of the name-only lookups: authors, ingredients, measurements,
preparations and tags. Each keeps its own subclasses so the OpenAPI component
names (TagRead, AuthorCreate, ...) stay as the frontend knows them."""

from pydantic import BaseModel, ConfigDict, StrictBool

from app.schemas.fields import Name


class LookupWrite(BaseModel):
    name: Name


class LookupRead(LookupWrite):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class AliasedUpdate(LookupWrite):
    # The Lookups page's "Always match" box: the old name becomes an alias.
    keep_old_name: StrictBool = False


class AliasRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class AliasedRead(LookupRead):
    """A lookup whose rows can have aliases: other names that match them. Tags have none."""

    aliases: list[AliasRead]


class DedupedUse(BaseModel):
    """What the lookup routes add to a row of a kind on the Duplicates page. Recipes nest the plain read schema."""

    recipe_count: int
    # The rows it's marked "not the same" as.
    not_duplicates: list[LookupRead]
