import copy
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, select, update
from sqlalchemy.orm import Session

from app.models import Recipe, RecipeImportRecord
from app.services import fetch
from tests.test_imports import JPEG, FakeApi, fake_api, message, recipe_site  # noqa: F401 — fixtures

# Written for these tests.
TEXT = """Creamed Potatoes
2 pounds potatoes, peeled
2 scallions
1/5 cup cream
1 teaspoon salt
Boil the potatoes until tender. Drain them well.
Mash with the cream, scallions and salt."""


def item(numerator: int, denominator: int, measurement: str, ingredient: str, note: str | None = None) -> dict:
    return {
        "amount_numerator": numerator,
        "amount_denominator": denominator,
        "measurement": measurement,
        "ingredient": ingredient,
        "preparation": None,
        "group": None,
        "note": note,
    }


DRAFT = {
    "name": "Creamed Potatoes",
    "servings": None,
    "active_cook_time": None,
    "inactive_cook_time": None,
    "notes": "The recipe uses 1/5 cup cream.",
    "author": None,
    "ingredients": [
        item(2, 1, "pound", "potato"),
        item(2, 1, "whole", "scallion"),
        item(1, 4, "cup", "cream"),
        item(1, 1, "teaspoon", "salt"),
    ],
    "requirements": [],
    "steps": ["Boil the potatoes until tender. Drain them well.", "Mash with the cream, scallions and salt."],
}


def names(client: TestClient, kind: str) -> dict[str, int]:
    return {row["name"]: row["id"] for row in client.get(f"/{kind}s/").json()}


def name_id(client: TestClient, kind: str, name: str) -> int:
    return names(client, kind).get(name) or client.post(f"/{kind}s/", json={"name": name}).json()["id"]


def save(client: TestClient, draft: dict, import_id: int | None, **fields) -> dict:
    """What the review screen does: creates the draft's new names, then the recipe."""
    lines = [
        {
            "ingredient_id": name_id(client, "ingredient", line["ingredient"]),
            "measurement_id": name_id(client, "measurement", line["measurement"]),
            **{key: line[key] for key in ("amount_numerator", "amount_denominator", "note")},
        }
        for line in draft["ingredients"]
    ]
    body = {
        "name": draft["name"],
        "notes": draft["notes"],
        "import_id": import_id,
        "recipe_ingredients": lines,
        "steps": [{"text": step} for step in draft["steps"]],
        **fields,
    }
    response = client.post("/recipes/", json=body)
    assert response.status_code == 201, response.text
    return response.json()


Import = Callable[..., dict]


@pytest.fixture()
def imported(client: TestClient, fake_api: FakeApi) -> Import:  # noqa: F811
    """Imports TEXT, for which Claude returns `draft`, and saves `saved` (else the draft) as a recipe."""

    def run(draft: dict = DRAFT, saved: dict | None = None, **fields) -> dict:
        fake_api.body = message(json.dumps(draft))
        import_id = client.post("/imports/text", json={"text": TEXT}).json()["import_id"]
        return save(client, saved or draft, import_id, **fields)

    return run


def changed(index: int, **fields) -> dict:
    draft = copy.deepcopy(DRAFT)
    draft["ingredients"][index].update(fields)
    return draft


SALTY = changed(3, amount_numerator=2)  # 2 teaspoons of salt for the source's 1


def audit(client: TestClient, recipe: dict) -> dict:
    response = client.get(f"/recipes/{recipe['id']}/audit")
    assert response.status_code == 200
    return response.json()


def kinds(client: TestClient, recipe: dict) -> list[str]:
    return [flag["kind"] for flag in audit(client, recipe)["flags"]]


def mark(client: TestClient, recipe: dict) -> None:
    response = client.put(f"/recipes/{recipe['id']}/checked", json={"fingerprint": audit(client, recipe)["fingerprint"]})
    assert response.status_code == 200 and response.json()["checked"] is True
    assert audit(client, recipe)["checked"] is True


## The draft


def stored_draft(db: Session) -> dict | None:
    return db.scalars(select(RecipeImportRecord.draft)).one()


def test_the_draft_is_kept_as_claude_returned_it(client: TestClient, imported: Import, db_session: Session):
    recipe = imported(changed(0, amount_numerator=3), saved=DRAFT)  # corrected on the review screen
    assert audit(client, recipe)["status"] == "clean"
    assert stored_draft(db_session) == changed(0, amount_numerator=3)
    client.delete(f"/recipes/{recipe['id']}")
    db_session.expire_all()
    assert stored_draft(db_session) == changed(0, amount_numerator=3)


@pytest.mark.parametrize("source", ["photos", "url"])
def test_photos_and_pages_keep_their_draft(client: TestClient, fake_api: FakeApi, recipe_site, db_session: Session, source: str):  # noqa: F811
    fake_api.body = message(json.dumps(DRAFT))
    body = {"photos": [JPEG]} if source == "photos" else {"url": "https://example.com/"}
    assert client.post(f"/imports/{source}", json=body).status_code == 200
    assert stored_draft(db_session) == DRAFT


@pytest.mark.parametrize("body", [message("", "refusal"), message('{"name": "Pan', "max_tokens")])
def test_no_draft_to_keep(client: TestClient, fake_api: FakeApi, db_session: Session, body: dict):  # noqa: F811
    fake_api.body = body
    client.post("/imports/text", json={"text": TEXT})
    assert stored_draft(db_session) is None


def test_the_history_does_not_load_drafts(client: TestClient, imported: Import, db_session: Session):
    imported()
    db_session.expunge_all()
    statements: list[str] = []
    event.listen(db_session.get_bind(), "before_cursor_execute", lambda *args: statements.append(args[2]))
    assert len(client.get("/imports/").json()) == 1
    assert statements and not any("recipe_imports.draft" in statement for statement in statements)
    row = db_session.scalars(select(RecipeImportRecord)).one()
    assert "draft" in inspect(row).unloaded


## One recipe


def test_a_clean_recipe(client: TestClient, imported: Import):
    result = audit(client, imported())
    assert (result["status"], result["reason"], result["flags"], result["checked"]) == ("clean", None, [], False)


def test_a_flag_says_what_differs_and_since_when(client: TestClient, imported: Import, db_session: Session):
    recipe = imported(SALTY)
    flag = {"kind": "amount", "source": "1 teaspoon salt", "recipe": "2 teaspoon salt"}
    result = audit(client, recipe)
    assert (result["status"], result["flags"]) == ("flagged", [{**flag, "origin": "draft"}])

    # Edited since.
    potatoes = recipe["recipe_ingredients"][0]["id"]
    assert client.patch(f"/recipes/{recipe['id']}/recipeingredients/{potatoes}", json={"amount_numerator": 3}).status_code == 200
    assert [(f["recipe"], f["origin"]) for f in audit(client, recipe)["flags"]] == [
        ("3 pound potato", "later"),
        ("2 teaspoon salt", "draft"),
    ]

    # Imported before drafts were kept.
    db_session.execute(update(RecipeImportRecord).values(draft=None))
    assert [f["origin"] for f in audit(client, recipe)["flags"]] == ["unknown", "unknown"]


def test_merging_a_unit_away_is_flagged(client: TestClient, imported: Import):
    recipe = imported()
    pound, cup = names(client, "measurement")["pound"], names(client, "measurement")["cup"]
    assert client.post(f"/measurements/{pound}/merge/{cup}").is_success
    assert [f["recipe"] for f in audit(client, recipe)["flags"]] == ["2 cup potato"]


def test_not_checkable(client: TestClient, imported: Import, fake_api: FakeApi, imports_dir: Path, db_session: Session):  # noqa: F811
    def reason(recipe: dict) -> str:
        result = audit(client, recipe)
        assert (result["status"], result["flags"]) == ("not_checkable", [])
        assert client.put(f"/recipes/{recipe['id']}/checked", json={"fingerprint": result["fingerprint"]}).status_code == 409
        return result["reason"]

    assert reason(save(client, DRAFT, None, name="Typed")) == "typed"

    fake_api.body = message(json.dumps(DRAFT))
    photos = client.post("/imports/photos", json={"photos": [JPEG]}).json()["import_id"]
    assert reason(save(client, DRAFT, photos, name="From photos")) == "photos"

    story = client.post("/imports/text", json={"text": "Boil some potatoes and mash them."}).json()["import_id"]
    assert reason(save(client, DRAFT, story, name="A story")) == "no_ingredients"

    recipe = imported()
    for path in imports_dir.glob("*.txt"):
        path.unlink()
    assert reason(recipe) == "missing_file"
    db_session.execute(update(RecipeImportRecord).values(original_parts=0))
    assert reason(recipe) == "no_original"

    counts = client.get("/audit/").json()
    assert counts == {"flagged": [], "clean": 0, "checked": 0, "not_checkable": 4}


PAGE = "<html><body>" + "".join(f"<p>{part}</p>" for part in TEXT.split("\n")) + "</body></html>"


def test_a_web_page(client: TestClient, fake_api: FakeApi, recipe_site, monkeypatch: pytest.MonkeyPatch):  # noqa: F811
    monkeypatch.setattr("tests.test_imports.RECIPE_PAGE", PAGE)
    fake_api.body = message(json.dumps(DRAFT))
    import_id = client.post("/imports/url", json={"url": "https://example.com/"}).json()["import_id"]
    recipe = save(client, DRAFT, import_id)
    assert [(flag["kind"], flag["source"]) for flag in audit(client, recipe)["flags"]] == [("unchecked_method", None)]
    text = client.get(f"/imports/{import_id}").json()["text"]
    assert (
        text in fake_api.requests[0]["messages"][0]["content"] and text.startswith("Creamed Potatoes") and "<p>" not in text
    )  # what Claude read, not the HTML

    monkeypatch.setattr(fetch, "MAX_TEXT", 100)
    assert audit(client, recipe)["reason"] == "cut_off"


def test_unknown_recipe_and_login(client: TestClient):
    assert client.get("/recipes/99/audit").status_code == 404
    assert client.put("/recipes/99/checked", json={"fingerprint": "x"}).status_code == 404
    assert client.delete("/recipes/99/checked").status_code == 404
    client.cookies.clear()
    assert client.get("/audit/").status_code == client.get("/recipes/1/audit").status_code == 401
    assert client.put("/recipes/1/checked", json={"fingerprint": "x"}).status_code == 401


## Marking


def flagged(client: TestClient) -> list[str]:
    return [row["name"] for row in client.get("/audit/").json()["flagged"]]


def test_marking_and_taking_it_back(client: TestClient, imported: Import):
    recipe = imported(SALTY)
    assert flagged(client) == ["Creamed Potatoes"]
    mark(client, recipe)
    assert flagged(client) == [] and client.get("/audit/").json()["checked"] == 1
    assert kinds(client, recipe) == ["amount"]  # still shown
    assert client.delete(f"/recipes/{recipe['id']}/checked").status_code == 204
    assert audit(client, recipe)["checked"] is False
    assert flagged(client) == ["Creamed Potatoes"]


def test_a_clean_recipe_cannot_be_marked(client: TestClient, imported: Import):
    recipe = imported()
    fingerprint = audit(client, recipe)["fingerprint"]
    assert client.put(f"/recipes/{recipe['id']}/checked", json={"fingerprint": fingerprint}).status_code == 409


def forget_draft(db: Session) -> None:
    db.execute(update(RecipeImportRecord).values(draft=None))
    db.commit()


def alias_of_scallion(client: TestClient) -> str:
    """Merges "scallion" into "green onion", which keeps it as an alias; returns that alias's URL."""
    scallion, onion = names(client, "ingredient")["scallion"], name_id(client, "ingredient", "green onion")
    assert client.post(f"/ingredients/{scallion}/merge/{onion}").is_success
    (row,) = [row for row in client.get("/ingredients/").json() if row["id"] == onion]
    return f"/ingredients/{onion}/aliases/{row['aliases'][0]['id']}"


@pytest.mark.parametrize("what", ["content", "flags"])
def test_changed_since_the_page_was_loaded(client: TestClient, imported: Import, db_session: Session, what: str):
    recipe = imported(SALTY)
    forget_draft(db_session)
    alias = alias_of_scallion(client)
    seen = audit(client, recipe)["fingerprint"]
    if what == "content":
        client.patch(f"/recipes/{recipe['id']}/recipeingredients/{recipe['recipe_ingredients'][0]['id']}", json={"amount_numerator": 3})
    else:
        assert client.delete(alias).is_success
    response = client.put(f"/recipes/{recipe['id']}/checked", json={"fingerprint": seen})
    assert response.status_code == 409
    assert audit(client, recipe)["checked"] is False and len(kinds(client, recipe)) == 2


def edit_amount(client: TestClient, recipe: dict, db: Session) -> None:
    client.patch(f"/recipes/{recipe['id']}/recipeingredients/{recipe['recipe_ingredients'][0]['id']}", json={"amount_numerator": 3})


def reorder(client: TestClient, recipe: dict, db: Session) -> None:
    lines = db.get_one(Recipe, recipe["id"]).recipe_ingredients
    lines[0].position, lines[1].position = lines[1].position, lines[0].position
    db.commit()


def merge_unit(client: TestClient, recipe: dict, db: Session) -> None:
    units = names(client, "measurement")
    assert client.post(f"/measurements/{units['pound']}/merge/{units['cup']}").is_success


def remove_alias(client: TestClient, recipe: dict, db: Session) -> None:
    alias = alias_of_scallion(client)
    assert audit(client, recipe)["checked"] is True  # the merge alone doesn't end it
    assert client.delete(alias).is_success


def delete_note(client: TestClient, recipe: dict, db: Session) -> None:
    assert client.patch(f"/recipes/{recipe['id']}", json={"notes": None}).is_success


def add_step(client: TestClient, recipe: dict, db: Session) -> None:
    assert client.post(f"/recipes/{recipe['id']}/steps", json={"text": "Serve hot."}).is_success


@pytest.mark.parametrize("change", [edit_amount, reorder, merge_unit, remove_alias, delete_note, add_step])
def test_what_ends_a_mark(client: TestClient, imported: Import, db_session: Session, change: Callable):
    recipe = imported(SALTY)
    forget_draft(db_session)
    mark(client, recipe)
    change(client, recipe, db_session)
    assert audit(client, recipe)["checked"] is False
    assert flagged(client) == ["Creamed Potatoes"]


def test_a_rename_or_fewer_flags_keep_a_mark(client: TestClient, imported: Import):
    recipe = imported(SALTY)
    mark(client, recipe)
    alias_of_scallion(client)
    salt = names(client, "ingredient")["salt"]
    assert client.patch(f"/ingredients/{salt}", json={"name": "kosher salt"}).is_success
    assert client.patch(
        f"/recipes/{recipe['id']}/recipeingredients/{recipe['recipe_ingredients'][3]['id']}", json={"group": "Seasoning"}
    ).is_success
    assert audit(client, recipe)["checked"] is True


## The list


def test_the_flagged_list_and_its_cookbook_filter(client: TestClient, imported: Import, cookbook):
    other = client.post("/cookbooks/", json={"name": "Another", "author_id": cookbook.author.id}).json()["id"]
    first = imported(SALTY, name="B", cookbook_id=cookbook.id)
    imported(SALTY, name="A", cookbook_id=other)
    imported(name="Clean", cookbook_id=cookbook.id)
    save(client, DRAFT, None, name="Typed", cookbook_id=cookbook.id)

    everything = client.get("/audit/").json()
    assert [row["name"] for row in everything["flagged"]] == ["A", "B"]
    one = client.get("/audit/", params={"cookbook_id": cookbook.id}).json()
    assert one == {
        "flagged": [
            {"id": first["id"], "name": "B", "cookbook": cookbook.name, "import_id": first["source_import"]["id"], "flag_count": 1}
        ],
        "clean": 1,
        "checked": 0,
        "not_checkable": 1,
    }
    assert client.get("/audit/", params={"cookbook_id": 0}).status_code == 422
