"""Generic CRUD: the name-only lookups in routers/lookups.py, plus update/delete for recipe children."""

from collections.abc import Sequence

from pydantic import BaseModel
from sqlalchemy import Column, delete, select, update
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.models import Author, Cookbook, Ingredient, Measurement, Preparation, Recipe, RecipeIngredient, Tag
from app.models.recipe import recipe_tags
from app.services.lookup_log import Change
from app.services.lookup_use import recipe_counts
from app.services.matching import ALIASES, Alias, Lookup, name_key


def get_item[M](db: Session, model: type[M], item_id: int) -> M | None:
    return db.get(model, item_id)


def get_items[M](db: Session, model: type[M]) -> Sequence[M]:
    # NOCASE names, so the order ignores case.
    return db.execute(select(model).order_by(model.name)).scalars().all()  # pyright: ignore[reportAttributeAccessIssue]  every lookup has a name


class AliasConflictError(Exception):
    """A row name and an alias of the same kind would match the same names."""


class ShortAliasError(Exception):
    """An alias with fewer than two letters: matching ignores case, so "t" would also catch "T"."""


def _check_not_an_alias(db: Session, model: type, name: str) -> None:
    if (alias := ALIASES.get(model)) and db.scalar(select(alias.id).where(alias.key == name_key(name))):
        raise AliasConflictError


def _row_keys(db: Session, model: type, besides: int | None = None) -> set[str]:
    # shortcut: reads every name of the kind, like match(); fine at a few thousand rows.
    return {name_key(name) for name in db.scalars(select(model.name).where(model.id != besides))}  # pyright: ignore[reportAttributeAccessIssue]


def _too_short(key: str) -> bool:
    return sum(c.isalpha() for c in key) < 2


def add_alias(db: Session, model: type, row_id: int, name: str) -> bool:
    """Adds name as an alias of the row, without committing. False if it already was that row's alias."""
    key, alias = name_key(name), ALIASES[model]
    if _too_short(key):
        raise ShortAliasError
    if existing := db.scalar(select(alias).where(alias.key == key)):
        if existing.row_id == row_id:
            return False
        raise AliasConflictError
    if key in _row_keys(db, model):
        raise AliasConflictError
    db.add(alias(name=name.strip(), key=key, row_id=row_id))
    db.flush()  # so a second alias of the same key in this save finds this one
    return True


def delete_alias(db: Session, model: type, row_id: int, alias_id: int) -> bool:
    """Removes one of the row's aliases; False if the row has no alias of that id."""
    alias = ALIASES[model]
    found = db.execute(delete(alias).where(alias.id == alias_id, alias.row_id == row_id)).rowcount  # pyright: ignore[reportAttributeAccessIssue]
    db.commit()
    return bool(found)


def create_item[M](db: Session, model: type[M], item_in: BaseModel) -> M:
    _check_not_an_alias(db, model, item_in.name)  # pyright: ignore[reportAttributeAccessIssue]  every lookup has a name
    db_model = model(**item_in.model_dump())
    db.add(db_model)
    db.commit()
    db.refresh(db_model)
    return db_model


def update_item[M](db: Session, item: M, item_in: BaseModel) -> M:
    for field, value in item_in.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    db.commit()
    db.refresh(item)
    return item


def rename_item[M: Author | Ingredient | Measurement | Preparation | Tag](
    db: Session, model: type[M], item: M, name: str, *, keep_old_name: bool = False
) -> list[Change]:
    """Renames the row; with keep_old_name its old name becomes an alias, unless the new name already matches it."""
    _check_not_an_alias(db, model, name)
    if name == item.name:
        return []
    change = rename_change(db, model, item, name)
    old_name, item.name = item.name, name
    db.flush()
    if keep_old_name and name_key(old_name) != name_key(name):
        add_alias(db, model, item.id, old_name)
    db.commit()
    db.refresh(item)
    return [change]


def rename_change(db: Session, model: type, item: Lookup | Tag, name: str) -> Change:
    """The log's line for a rename; take it before renaming."""
    return Change("rename", f"{item.name} -> {name}", recipe_counts(db, model, item.id).get(item.id, 0))


def delete_item(db: Session, item: object) -> None:
    db.delete(item)
    db.commit()


class MergeIntoItselfError(Exception):
    pass


# For each lookup, the columns that name one of its rows; merge_item points them all at the kept row.
_REFERENCES: dict[type, list[InstrumentedAttribute | Column]] = {
    Ingredient: [RecipeIngredient.ingredient_id],
    Measurement: [RecipeIngredient.measurement_id],
    Preparation: [RecipeIngredient.preparation_id],
    Author: [Cookbook.author_id, Recipe.author_id],
    Tag: [recipe_tags.c.tag_id],
}


def merge_item[M: Author | Ingredient | Measurement | Preparation | Tag](db: Session, model: type[M], item: M, into: M) -> list[Change]:
    """merge_rows in a transaction of its own."""
    if item.id == into.id:
        raise MergeIntoItselfError
    change = merge_change(db, model, item, into)
    merge_rows(db, model, item, into)
    db.commit()
    db.refresh(into)
    return [change]


def merge_change(db: Session, model: type, item: Lookup | Tag, into: Lookup | Tag) -> Change:
    """The log's line for a merge; take it before merging."""
    return Change("merge", f"{item.name} -> {into.name}", recipe_counts(db, model, item.id).get(item.id, 0))


def merge_rows[M: Author | Ingredient | Measurement | Preparation | Tag](db: Session, model: type[M], item: M, into: M) -> None:
    """Points everything that names item at into instead and deletes item, without committing.

    A clash the kept row can't take (an author with a cookbook of the same name) fails as a 409 with nothing changed.
    """
    old, kept = item.id, into.id
    if model is Tag:
        # A recipe with both tags keeps the kept one, once.
        both = select(recipe_tags.c.recipe_id).where(recipe_tags.c.tag_id == kept)
        db.execute(delete(recipe_tags).where(recipe_tags.c.tag_id == old, recipe_tags.c.recipe_id.in_(both)))
    for column in _REFERENCES[model]:
        db.execute(update(column.table).where(column == old).values({column.name: kept}))
    if alias := ALIASES.get(model):
        _move_aliases(db, alias, item, into)
    # Its shopping list ticks go with it (ON DELETE CASCADE) rather than move: they're keyed by ingredient and
    # measurement, so they could clash with the kept row's, and the merged line then shows as still to buy.
    db.execute(delete(model).where(model.id == old))


def _move_aliases(db: Session, alias: type[Alias], item: Lookup, into: Lookup) -> None:
    """Gives into the merged row's aliases and its name as one more, so imports of either keep matching into.

    Skipped: names into already matches, one-letter names, and names another row matches (a near-duplicate
    both rows have, which the user can merge too). The skipped aliases go with the merged row.
    """
    taken = _row_keys(db, type(item), besides=item.id) | {a.key for a in into.aliases}
    for existing in list(item.aliases):
        if existing.key not in taken:
            existing.row_id = into.id
            taken.add(existing.key)
    if (key := name_key(item.name)) not in taken and not _too_short(key):
        db.add(alias(name=item.name, key=key, row_id=into.id))
    db.flush()
    db.expire(into, ["aliases"])
