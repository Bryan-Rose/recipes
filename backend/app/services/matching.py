"""Finds the stored lookup row an imported name means, by fixed rules (the same as `matchName` in the frontend)."""

import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Author,
    AuthorAlias,
    Ingredient,
    IngredientAlias,
    Measurement,
    MeasurementAlias,
    Preparation,
    PreparationAlias,
)

Lookup = Ingredient | Measurement | Preparation | Author
Alias = IngredientAlias | MeasurementAlias | PreparationAlias | AuthorAlias

# Each kind's alias table. Tags have none.
ALIASES: dict[type, type[Alias]] = {
    Ingredient: IngredientAlias,
    Measurement: MeasurementAlias,
    Preparation: PreparationAlias,
    Author: AuthorAlias,
}


def name_key(name: str) -> str:
    """The name lower-cased and trimmed, without accents, hyphens as spaces, and its last word singular.

    Alias rows store this as their key: changing the rules needs a migration that recomputes every alias key and
    resolves any collisions the new rules create.
    """
    text = unicodedata.normalize("NFKD", name.strip().lower())
    word = "".join(c for c in text if not unicodedata.combining(c)).replace("-", " ")
    # Not a dictionary: just enough for a plural and its singular to meet ("glass" stays "glass").
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if re.search(r"(ch|sh|x|z|ss|o)es$", word):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def match[T: Lookup](db: Session, model: type[T], name: str) -> T | None:
    """The oldest row named `name` ignoring case, else the oldest whose name_key is the same, else the one with an
    alias of that key. No alias shares a key with a row name, so checking aliases last only saves a query."""
    # Compared here, not by the NOCASE column, which folds ASCII only: it would tell "crème" and "CRÈME" apart.
    # shortcut: scans the kind's names on each call: 0.04 s at 3,000 rows, a second or two per recipe of a cookbook import
    # beside Claude's several. Preload them if a kind reaches tens of thousands.
    rows = db.scalars(select(model).order_by(model.id)).all()
    exact, key = name.strip().lower(), name_key(name)
    if row := next((row for row in rows if row.name.strip().lower() == exact), None):
        return row
    if row := next((row for row in rows if name_key(row.name) == key), None):
        return row
    alias = ALIASES[model]
    return db.scalars(select(model).join(alias, alias.row_id == model.id).where(alias.key == key)).first()
