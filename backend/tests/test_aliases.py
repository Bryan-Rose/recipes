"""Lookup aliases (#233): other names that match a row, recorded by merges and the review screen's "Always match" box."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Ingredient, IngredientAlias, Recipe
from app.services.matching import match

KINDS = ["ingredients", "measurements", "preparations", "authors"]


def _id(client: TestClient, kind: str, name: str) -> int:
    response = client.post(f"/{kind}/", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _row(client: TestClient, kind: str, row_id: int) -> dict:
    return client.get(f"/{kind}/{row_id}").json()


def _aliases(client: TestClient, kind: str, row_id: int) -> list[str]:
    return [alias["name"] for alias in _row(client, kind, row_id)["aliases"]]


def _merged(client: TestClient, kind: str, keep: str, *others: str) -> int:
    """A row named keep, with each of others merged into it."""
    kept = _id(client, kind, keep)
    for other in others:
        assert client.post(f"/{kind}/{_id(client, kind, other)}/merge/{kept}").status_code == 200
    return kept


def _recipe(client: TestClient, ingredient_id: int, measurement_id: int, preparation_id: int | None = None, **aliases):
    line = {"ingredient_id": ingredient_id, "measurement_id": measurement_id, "preparation_id": preparation_id, "amount_numerator": 1}
    return client.post("/recipes/", json={"name": "Soup", "recipe_ingredients": [{**line, "aliases": aliases}]})


def _recipe_count(db: Session) -> int:
    return db.scalar(select(func.count(Recipe.id))) or 0


@pytest.mark.parametrize("kind", KINDS)
def test_merge_records_the_name_and_moves_aliases(client: TestClient, kind: str):
    scallion = _merged(client, kind, "scallion", "spring onion")
    kept = _merged(client, kind, "green onion")

    response = client.post(f"/{kind}/{scallion}/merge/{kept}")

    assert response.status_code == 200
    assert [a["name"] for a in response.json()["aliases"]] == ["scallion", "spring onion"]
    assert [row["name"] for row in client.get(f"/{kind}/").json()] == ["green onion"]


@pytest.mark.parametrize(
    ("kept", "merged", "others"),
    [
        ("green onion", "green-onions", []),  # a variant the kept name already matches
        ("green onion", "scallion", ["Scallions"]),  # a near-duplicate row that still matches it
        ("teaspoon", "t", []),  # one letter
    ],
)
def test_merge_skips_names_already_covered(client: TestClient, kept: str, merged: str, others: list[str]):
    kept_id, merged_id = _id(client, "measurements", kept), _id(client, "measurements", merged)
    for other in others:
        _id(client, "measurements", other)

    assert client.post(f"/measurements/{merged_id}/merge/{kept_id}").status_code == 200

    assert _aliases(client, "measurements", kept_id) == []
    assert sorted(row["name"] for row in client.get("/measurements/").json()) == sorted([kept, *others])


def test_tags_have_no_aliases(client: TestClient):
    kept, merged = _id(client, "tags", "vegan"), _id(client, "tags", "plant based")
    response = client.post(f"/tags/{merged}/merge/{kept}")
    assert response.json() == {"id": kept, "name": "vegan", "recipe_count": 0}
    assert client.delete(f"/tags/{kept}/aliases/1").status_code == 404  # no such route


def test_matching_through_an_alias(client: TestClient, db_session: Session):
    kept = _merged(client, "ingredients", "green onion", "scallion")
    found = match(db_session, Ingredient, "Scallions")
    assert found is not None and found.id == kept


@pytest.mark.parametrize("kind", KINDS)
def test_remove_an_alias(client: TestClient, kind: str):
    kept = _merged(client, kind, "green onion", "scallion", "spring onion")
    alias_id = _row(client, kind, kept)["aliases"][0]["id"]

    assert client.delete(f"/{kind}/{kept}/aliases/{alias_id}").status_code == 204

    assert _aliases(client, kind, kept) == ["spring onion"]
    assert client.delete(f"/{kind}/{kept}/aliases/{alias_id}").status_code == 404


def test_another_rows_alias_is_not_found(client: TestClient):
    kept = _merged(client, "ingredients", "green onion", "scallion")
    other = _id(client, "ingredients", "leek")
    alias_id = _row(client, "ingredients", kept)["aliases"][0]["id"]

    assert client.delete(f"/ingredients/{other}/aliases/{alias_id}").status_code == 404
    assert _aliases(client, "ingredients", kept) == ["scallion"]


def test_removing_an_alias_leaves_recipes_alone(client: TestClient, db_session: Session):
    cup = _id(client, "measurements", "cup")
    scallion = _id(client, "ingredients", "scallion")
    recipe_id = _recipe(client, scallion, cup).json()["id"]
    kept = _merged(client, "ingredients", "green onion")
    client.post(f"/ingredients/{scallion}/merge/{kept}")
    alias_id = _row(client, "ingredients", kept)["aliases"][0]["id"]

    client.delete(f"/ingredients/{kept}/aliases/{alias_id}")

    line = client.get(f"/recipes/{recipe_id}").json()["recipe_ingredients"][0]
    assert line["ingredient"]["name"] == "green onion"
    assert match(db_session, Ingredient, "scallion") is None


def test_deleting_a_row_removes_its_aliases(client: TestClient, db_session: Session):
    chervil = _merged(client, "ingredients", "chervil", "french parsley")

    assert client.delete(f"/ingredients/{chervil}").status_code == 204

    assert db_session.scalar(select(func.count(IngredientAlias.id))) == 0
    _id(client, "ingredients", "french parsley")  # the name is free again


@pytest.mark.parametrize("kind", KINDS)
def test_a_row_cant_take_an_aliases_name(client: TestClient, kind: str):
    kept = _merged(client, kind, "green onion", "scallion")
    leek = _id(client, kind, "leek")

    assert client.post(f"/{kind}/", json={"name": "Scallions"}).status_code == 409
    assert client.patch(f"/{kind}/{leek}", json={"name": "scallion"}).status_code == 409

    assert sorted(row["name"] for row in client.get(f"/{kind}/").json()) == ["green onion", "leek"]
    assert _aliases(client, kind, kept) == ["scallion"]


def test_renaming_a_row_to_its_own_alias_doesnt_blame_another_row(client: TestClient):
    kept = _merged(client, "ingredients", "green onion", "scallion")

    response = client.patch(f"/ingredients/{kept}", json={"name": "scallion"})

    assert response.status_code == 409
    assert response.json()["detail"] == "That name already matches an alias or row"


## POST /recipes


@pytest.fixture()
def rows(client: TestClient) -> dict[str, int]:
    names = {"ingredient": "green onion", "measurement": "tablespoon", "preparation": "chopped"}
    return {kind: _id(client, f"{kind}s", name) for kind, name in names.items()}


def test_recipe_saves_its_aliases(client: TestClient, rows: dict[str, int], db_session: Session):
    response = _recipe(
        client, rows["ingredient"], rows["measurement"], rows["preparation"],
        ingredient="scallion", measurement="tbsp", preparation="chopped finely",
    )  # fmt: skip

    assert response.status_code == 201
    line = response.json()["recipe_ingredients"][0]
    assert line["ingredient"]["aliases"] == [{"id": 1, "name": "scallion"}]
    for kind, alias in (("ingredient", "scallion"), ("measurement", "tbsp"), ("preparation", "chopped finely")):
        assert _aliases(client, f"{kind}s", rows[kind]) == [alias]
    found = match(db_session, Ingredient, "scallions")
    assert found is not None and found.id == rows["ingredient"]


def test_recipe_saves_its_authors_alias(client: TestClient):
    author = _id(client, "authors", "Melissa Clark")
    body = {"name": "Soup", "author_id": author, "author_alias": "Melissa A. Clark"}

    assert client.post("/recipes/", json=body).status_code == 201

    assert _aliases(client, "authors", author) == ["Melissa A. Clark"]


def test_the_same_alias_twice_in_one_recipe(client: TestClient, rows: dict[str, int]):
    line = {"ingredient_id": rows["ingredient"], "measurement_id": rows["measurement"], "amount_numerator": 1}
    lines = [{**line, "aliases": {"ingredient": "scallion"}}, {**line, "aliases": {"ingredient": "Scallions"}}]

    assert client.post("/recipes/", json={"name": "Soup", "recipe_ingredients": lines}).status_code == 201

    assert _aliases(client, "ingredients", rows["ingredient"]) == ["scallion"]


@pytest.mark.parametrize("taken_by", ["row", "alias"])
def test_a_conflicting_alias_saves_nothing(client: TestClient, rows: dict[str, int], db_session: Session, taken_by: str):
    if taken_by == "row":
        _id(client, "ingredients", "scallion")  # created by someone else while the box was ticked
    else:
        _merged(client, "ingredients", "leek", "scallion")

    response = _recipe(client, rows["ingredient"], rows["measurement"], ingredient="scallion")

    assert response.status_code == 409
    assert _recipe_count(db_session) == 0
    assert _aliases(client, "ingredients", rows["ingredient"]) == []


@pytest.mark.parametrize("alias", ["T", "t ", "-t", "1 T"])
def test_a_one_letter_alias_saves_nothing(client: TestClient, rows: dict[str, int], db_session: Session, alias: str):
    response = _recipe(client, rows["ingredient"], rows["measurement"], measurement=alias)

    assert response.status_code == 422
    assert _recipe_count(db_session) == 0
    assert _aliases(client, "measurements", rows["measurement"]) == []


@pytest.mark.parametrize(
    "body",
    [
        {"author_alias": "Melissa A. Clark"},  # without an author_id
        {"recipe_ingredients": [{"ingredient_id": 1, "measurement_id": 2, "amount_numerator": 1, "aliases": {"preparation": "diced"}}]},
    ],
)
def test_an_alias_needs_its_row(client: TestClient, rows: dict[str, int], body: dict):
    assert client.post("/recipes/", json={"name": "Soup", **body}).status_code == 422


def test_the_line_routes_take_no_aliases(client: TestClient, rows: dict[str, int]):
    recipe_id = client.post("/recipes/", json={"name": "Soup"}).json()["id"]
    line = {"ingredient_id": rows["ingredient"], "measurement_id": rows["measurement"], "amount_numerator": 1}

    response = client.post(f"/recipes/{recipe_id}/recipeingredients/", json={**line, "aliases": {"ingredient": "scallion"}})

    assert response.status_code == 201
    assert _aliases(client, "ingredients", rows["ingredient"]) == []
