import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.models import Ingredient, IngredientAlias
from app.services.matching import match, name_key

# Shared with the frontend's Vitest, so the pickers and imports match names the same way.
CASES = json.loads((Path(__file__).parents[2] / "frontend/src/test/name-matching.json").read_text())["cases"]


@pytest.mark.parametrize("case", CASES, ids=[f"{c['name']!r} in {c['stored']}" for c in CASES])
def test_shared_cases(db_session: Session, case: dict):
    for name in case["stored"]:  # in age order: ids ascend
        row = Ingredient(name=name)
        row.aliases = [IngredientAlias(name=alias, key=name_key(alias)) for alias in case.get("aliases", {}).get(name, [])]
        db_session.add(row)
        db_session.flush()
    found = match(db_session, Ingredient, case["name"])
    assert (found and found.name) == case["matches"]
