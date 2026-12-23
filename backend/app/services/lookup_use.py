"""How much each lookup row is used, and which rows it's marked not the same as: what the lookup routes add to a row."""

from collections import defaultdict
from collections.abc import Iterable, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Session, aliased

from app.models import (
    Author,
    Cookbook,
    Ingredient,
    IngredientNotDuplicate,
    Measurement,
    MeasurementNotDuplicate,
    Preparation,
    PreparationNotDuplicate,
    Recipe,
    RecipeIngredient,
    Tag,
)
from app.models.recipe import recipe_tags

Deduped = Ingredient | Measurement | Preparation
NotDuplicate = IngredientNotDuplicate | MeasurementNotDuplicate | PreparationNotDuplicate

# The kinds on the Duplicates page: each one's table of pairs, and the column of a recipe line that names it.
NOT_DUPLICATES: dict[type, type[NotDuplicate]] = {
    Ingredient: IngredientNotDuplicate,
    Measurement: MeasurementNotDuplicate,
    Preparation: PreparationNotDuplicate,
}
LINE_COLUMN: dict[type, InstrumentedAttribute] = {
    Ingredient: RecipeIngredient.ingredient_id,
    Measurement: RecipeIngredient.measurement_id,
    Preparation: RecipeIngredient.preparation_id,
}


def recipe_counts(db: Session, model: type, row_id: int | None = None) -> dict[int, int]:
    """How many recipes use each row of the kind (or just row_id); rows no recipe uses are left out.

    An author's recipes are the ones naming it plus its cookbooks' (which never name an author themselves).
    """
    if model is Author:
        queries = [
            (Recipe.author_id, select(Recipe.author_id, func.count())),
            (Cookbook.author_id, select(Cookbook.author_id, func.count()).join(Recipe, Recipe.cookbook_id == Cookbook.id)),
        ]
    elif model is Tag:
        queries = [(recipe_tags.c.tag_id, select(recipe_tags.c.tag_id, func.count()))]
    else:
        column = LINE_COLUMN[model]
        # distinct: a recipe can name the same row on several lines.
        queries = [(column, select(column, func.count(RecipeIngredient.recipe_id.distinct())))]
    counts: defaultdict[int, int] = defaultdict(int)
    for column, query in queries:
        query = query.where(column.is_not(None) if row_id is None else column == row_id)
        for key, count in db.execute(query.group_by(column)):
            counts[key] += count
    return dict(counts)


def _not_duplicates(db: Session, model: type, row_id: int | None) -> dict[int, list[dict]]:
    pairs = NOT_DUPLICATES[model]
    low, high = aliased(model), aliased(model)
    query = (
        select(low.id, low.name, high.id, high.name)
        .select_from(pairs)
        .join(low, low.id == pairs.low_id)
        .join(high, high.id == pairs.high_id)
    )
    if row_id is not None:
        query = query.where((pairs.low_id == row_id) | (pairs.high_id == row_id))
    found: defaultdict[int, list[dict]] = defaultdict(list)
    for low_id, low_name, high_id, high_name in db.execute(query):
        found[low_id].append({"id": high_id, "name": high_name})
        found[high_id].append({"id": low_id, "name": low_name})
    for rows in found.values():
        rows.sort(key=lambda row: row["name"].lower())
    return found


def with_use(db: Session, model: type, rows: Sequence) -> list[dict]:
    """The rows as their *WithUse schemas read them; each schema picks the fields its kind has."""
    row_id = rows[0].id if len(rows) == 1 else None
    recipes = recipe_counts(db, model, row_id)
    pairs = _not_duplicates(db, model, row_id) if model in NOT_DUPLICATES else {}
    cookbooks: dict[int, int] = {}
    if model is Author:
        cookbooks = {author: count for author, count in db.execute(select(Cookbook.author_id, func.count()).group_by(Cookbook.author_id))}
    return [
        {
            "id": row.id,
            "name": row.name,
            "aliases": getattr(row, "aliases", []),  # tags have none
            "recipe_count": recipes.get(row.id, 0),
            "cookbook_count": cookbooks.get(row.id, 0),
            "not_duplicates": pairs.get(row.id, []),
        }
        for row in rows
    ]


def lines_using(db: Session, model: type, row_id: int) -> Iterable[RecipeIngredient]:
    """The first few recipe lines that name the row, to show what it means there."""
    return db.scalars(select(RecipeIngredient).where(LINE_COLUMN[model] == row_id).order_by(RecipeIngredient.id).limit(3))


def names_new_from(db: Session, model: type, cookbook_id: int) -> set[int]:
    """The rows that this cookbook's recipes use and no other recipe does."""
    column, book = LINE_COLUMN[model], func.coalesce(Recipe.cookbook_id, 0)
    query = select(column).join(Recipe, Recipe.id == RecipeIngredient.recipe_id).where(column.is_not(None)).group_by(column)
    return set(db.scalars(query.having(func.min(book) == cookbook_id, func.max(book) == cookbook_id)))
