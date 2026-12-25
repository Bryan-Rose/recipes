"""The Duplicates page and what it adds to the lookup routes (#241): suggestions, group merges, "not the same", counts, the log."""

import logging
from itertools import count
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Ingredient, IngredientNotDuplicate, MeasurementNotDuplicate, PreparationNotDuplicate
from app.services import lookups
from app.services.matching import match

KINDS = ["ingredients", "measurements", "preparations"]
FIELD = {"ingredients": "ingredient_id", "measurements": "measurement_id", "preparations": "preparation_id"}
_names = count()


def _id(client: TestClient, kind: str, name: str) -> int:
    response = client.post(f"/{kind}/", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _use(client: TestClient, kind: str, row_id: int, times: int = 1, **recipe) -> None:
    """Adds `times` recipes that name the row, each on two lines."""
    for other in KINDS:
        if other != kind and not client.get(f"/{other}/").json():
            _id(client, other, f"filler {other}")
    line = {FIELD[other]: row_id if other == kind else client.get(f"/{other}/").json()[0]["id"] for other in KINDS}
    for _ in range(times):
        body = {"name": f"Recipe {next(_names)}", "recipe_ingredients": [{**line, "amount_numerator": 2}] * 2, **recipe}
        response = client.post("/recipes/", json=body)
        assert response.status_code == 201, response.text


def _rows(client: TestClient, kind: str = "ingredients", **uses: int) -> dict[str, int]:
    """Rows by name, each used by that many recipes; "_" in a name stands for a space."""
    ids = {}
    for name, times in uses.items():
        name = name.replace("_", " ")
        ids[name] = _id(client, kind, name)
        _use(client, kind, ids[name], times)
    return ids


def _add(client: TestClient, *names: str, kind: str = "ingredients") -> dict[str, int]:
    return {name: _id(client, kind, name) for name in names}


def _groups(client: TestClient, kind: str = "ingredients", **params) -> list[list[str]]:
    response = client.get(f"/{kind}/duplicates", params=params)
    assert response.status_code == 200, response.text
    return [[row["name"] for row in group["rows"]] for group in response.json()]


def _sets(client: TestClient, kind: str = "ingredients") -> list[set[str]]:
    return [set(group) for group in _groups(client, kind)]


def _names_of(client: TestClient, kind: str = "ingredients") -> list[str]:
    return [row["name"] for row in client.get(f"/{kind}/").json()]


def _aliases(client: TestClient, row_id: int) -> list[str]:
    return sorted(alias["name"] for alias in client.get(f"/ingredients/{row_id}").json()["aliases"])


def _merge(client: TestClient, keep: int, *others: int, name: str | None = None, not_same: tuple[int, ...] = (), kind: str = "ingredients"):
    body = {"keep_id": keep, "keep_name": name, "merge_ids": others, "not_same_ids": not_same}
    return client.post(f"/{kind}/duplicates/merge", json=body)


def _not_same(client: TestClient, a: int, b: int, kind: str = "ingredients"):
    return client.post(f"/{kind}/{a}/not-duplicates/{b}")


## Suggestions


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["yellow onion", "onion, yellow"], [{"yellow onion", "onion, yellow"}]),
        (["yellow onions", "onions, yellow"], [{"yellow onions", "onions, yellow"}]),  # the plural moved
        (["jalapeno pepper", "jalepeno peper"], [{"jalapeno pepper", "jalepeno peper"}]),  # two letters
        (["jalapeno pepper", "jalepino peper"], []),  # three
        (["chili", "chilli"], [{"chili", "chilli"}]),  # one letter in a short name
        (["chili", "chillis"], [{"chili", "chillis"}]),  # compared as "chilli"
        (["basil", "bacon"], []),  # two or more letters in a short name
        (["pear", "peas"], []),  # "pea" has three letters
        (["scallion", "scallions"], [{"scallion", "scallions"}]),
        (["chili flake", "chilli flake", "flake, chili"], [{"chili flake", "chilli flake", "flake, chili"}]),
        (["potato", "yukon gold potato", "russet potato"], [{"potato", "yukon gold potato"}, {"potato", "russet potato"}]),
        (["oil", "extra-virgin olive oil", "olive oil"], [{"oil", "olive oil"}, {"oil", "extra-virgin olive oil"}, {"olive oil", "extra-virgin olive oil"}]),
        (["soil", "oil"], []),  # not a whole word
        (["½", "¼"], []),  # no words or letters to compare
        (["leek", "carrot"], []),
    ],
)  # fmt: skip
def test_suggested_names(client: TestClient, names: list[str], expected: list[set[str]]):
    _add(client, *names)
    found = _sets(client)
    assert sorted(map(sorted, found)) == sorted(map(sorted, expected))


def test_short_units_arent_suggested(client: TestClient):
    _add(client, "g", "kg", "mg", "l", "ml", kind="measurements")
    assert _groups(client, "measurements") == []


def test_sizes_arent_suggested(client: TestClient):
    """Merging them would lose the size."""
    _add(client, "can", "14.5-ounce can", "15-ounce can", "15.5-ounce can", "15.5-ounce cann", kind="measurements")
    assert _sets(client, "measurements") == [{"15.5-ounce can", "15.5-ounce cann"}]


def test_kinds_are_separate_and_preparations_have_no_name_ending_hint(client: TestClient):
    _add(client, "yellow onion", "onion, yellow")
    _add(client, "tablespoon", "tablespon", kind="measurements")
    _add(client, "thinly sliced", "halved lengthwise and thinly sliced", "chopped", "choped", kind="preparations")

    assert _sets(client, "measurements") == [{"tablespoon", "tablespon"}]
    assert _sets(client, "preparations") == [{"chopped", "choped"}]


def test_suggestions_dont_change_matching(client: TestClient, db_session: Session):
    ids = _add(client, "yellow onion", "onion, yellow")
    found = match(db_session, Ingredient, "onion, yellow")
    assert found and found.id == ids["onion, yellow"]


def test_groups_are_ranked_by_hint_then_use_and_names_by_use(client: TestClient):
    ids = _rows(client, potato=5, russet_potato=1, yellow_onion=0, chili=1, chilli=0, scalion=1, scallion=2)
    _use(client, "ingredients", _id(client, "ingredients", "onion, yellow"))

    groups = client.get("/ingredients/duplicates").json()

    assert _groups(client) == [["onion, yellow", "yellow onion"], ["scallion", "scalion"], ["chili", "chilli"], ["potato", "russet potato"]]
    assert groups[1]["rows"][0] == {"id": ids["scallion"], "name": "scallion", "recipe_count": 2}


def test_a_cookbook_limits_the_groups_to_its_new_names(client: TestClient, cookbook):
    ids = _add(client, "scallion", "scallions", "chili", "chilli", "leek", "leeks")
    _use(client, "ingredients", ids["scallion"])
    _use(client, "ingredients", ids["chili"])
    _use(client, "ingredients", ids["scallions"], cookbook_id=cookbook.id)
    # Used by the cookbook, but not only by it.
    _use(client, "ingredients", ids["chilli"], cookbook_id=cookbook.id)
    _use(client, "ingredients", ids["chilli"])

    assert _groups(client, cookbook_id=cookbook.id) == [["scallion", "scallions"]]
    assert len(_groups(client)) == 3
    assert client.get("/ingredients/duplicates", params={"cookbook_id": cookbook.id + 1}).status_code == 404


@pytest.mark.parametrize("kind", ["authors", "tags"])
def test_authors_and_tags_have_no_duplicates_page(client: TestClient, kind: str):
    assert client.get(f"/{kind}/duplicates").status_code == 422  # read as an id
    assert client.post(f"/{kind}/duplicates/merge", json={}).status_code in (404, 405)
    assert client.get(f"/{kind}/1/uses").status_code == 404


## Not the same


@pytest.mark.parametrize("kind", KINDS)
def test_not_the_same_pairs(client: TestClient, db_session: Session, kind: str):
    ids = _add(client, "scallion", "scallions", kind=kind)
    a, b = ids["scallion"], ids["scallions"]

    assert _not_same(client, b, a, kind).status_code == 204
    assert _not_same(client, a, b, kind).status_code == 204  # stored already, either way round

    table = {"ingredients": IngredientNotDuplicate, "measurements": MeasurementNotDuplicate, "preparations": PreparationNotDuplicate}[kind]
    assert db_session.scalar(select(func.count(table.id))) == 1
    assert _groups(client, kind) == []
    assert client.get(f"/{kind}/{a}").json()["not_duplicates"] == [{"id": b, "name": "scallions"}]
    assert [row["not_duplicates"] for row in client.get(f"/{kind}/").json()] == [
        [{"id": b, "name": "scallions"}],
        [{"id": a, "name": "scallion"}],
    ]

    # A rename keeps the pair; removing it brings the suggestion back.
    client.patch(f"/{kind}/{b}", json={"name": "Scallions"})
    assert _groups(client, kind) == []
    assert client.delete(f"/{kind}/{a}/not-duplicates/{b}").status_code == 204
    assert client.delete(f"/{kind}/{a}/not-duplicates/{b}").status_code == 404
    assert _sets(client, kind) == [{"scallion", "Scallions"}]


def test_not_the_same_needs_two_rows(client: TestClient):
    a = _id(client, "ingredients", "leek")
    assert _not_same(client, a, a).status_code == 422
    assert _not_same(client, a, a + 1).status_code == 404
    assert _not_same(client, a + 1, a).status_code == 404


@pytest.mark.parametrize("remove", ["merge", "delete"])
def test_a_pair_goes_with_either_row(client: TestClient, db_session: Session, remove: str):
    ids = _add(client, "yukon gold potato", "potato", "gold potato")
    _not_same(client, ids["yukon gold potato"], ids["potato"])

    if remove == "merge":
        client.post(f"/ingredients/{ids['yukon gold potato']}/merge/{ids['gold potato']}")
    else:
        client.delete(f"/ingredients/{ids['yukon gold potato']}")

    assert db_session.scalar(select(func.count(IngredientNotDuplicate.id))) == 0


def test_a_third_name_doesnt_bring_a_dismissed_pair_back(client: TestClient):
    # "chili flakes" is a letter from both others, which are two letters from each other.
    ids = _add(client, "chilli flake", "chili flake", "chile flake")
    _not_same(client, ids["chilli flake"], ids["chile flake"])
    assert sorted(map(sorted, _sets(client))) == [["chile flake", "chili flake"], ["chili flake", "chilli flake"]]


## Merging a group


def test_merge_a_group(client: TestClient):
    ids = _rows(client, chili_flake=1, chilli_flake=2)
    ids |= _add(client, "flake, chili")

    response = _merge(client, ids["chilli flake"], ids["chili flake"], ids["flake, chili"])

    assert response.status_code == 200, response.text
    assert response.json()["kept"] == {"id": ids["chilli flake"], "name": "chilli flake"}
    assert sorted(response.json()["removed_ids"]) == sorted([ids["chili flake"], ids["flake, chili"]])
    row = client.get("/ingredients/").json()
    assert [(r["name"], r["recipe_count"]) for r in row] == [("chilli flake", 3)]
    assert _aliases(client, ids["chilli flake"]) == ["chili flake", "flake, chili"]


# What the typed name means, one case per row of the table in design.md decision 4. Rows are (name, role): the first
# ticked one is keep_id. `aliases` is on the first row.
@pytest.mark.parametrize(
    ("ticked", "unticked", "outside", "aliases", "typed", "left", "kept", "kept_aliases"),
    [
        # Nothing matches: keep_id is renamed, and its old name becomes an alias.
        (["crushed red pepper flakes", "red pepper flakes, crushed"], [], [], [], "red pepper flake",
         ["red pepper flake"], "red pepper flake", ["crushed red pepper flakes", "red pepper flakes, crushed"]),
        # ...once the plural sibling that shares its key is merged away.
        (["scallion", "scallions"], [], [], [], "green onion", ["green onion"], "green onion", ["scallion"]),
        # ...but not while an unticked one still holds the key.
        (["scallion"], ["scallions"], [], [], "green onion", ["green onion", "scallions"], "green onion", []),
        # A one-letter old name can't be an alias.
        (["T", "tbsp"], [], [], [], "tablespoon", ["tablespoon"], "tablespoon", ["tbsp"]),
        # A row outside the group, by name...
        (["scallion", "scallions"], [], ["green onion"], [], "Green Onion", ["green onion"], "green onion", ["scallions"]),
        (["scallion", "spring onion"], [], ["Scallions"], [], "scallions", ["Scallions"], "Scallions", ["spring onion"]),
        # ...and by key, before the group's own row of that key.
        (["green onion", "spring onion"], [], ["green onions"], [], "green-onion", ["green onions"], "green onions", ["spring onion"]),
        # A ticked row, but for case: renamed, with no alias. Also when it isn't keep_id...
        (["Yellow Onion", "onion, yellow"], [], [], [], "yellow onion", ["yellow onion"], "yellow onion", ["onion, yellow"]),
        (["onion, yellow", "Yellow Onion"], [], [], [], "yellow onion", ["yellow onion"], "yellow onion", ["onion, yellow"]),
        # ...or an outside row shares its key.
        (["scallion", "spring onion"], [], ["scallions"], [], "Scallion", ["Scallion", "scallions"], "Scallion", ["spring onion"]),
        # The kept row's own alias swaps places with its name.
        (["scallion", "scallions"], [], [], ["green onion"], "green onion", ["green onion"], "green onion", ["scallion"]),
    ],
)  # fmt: skip
def test_the_typed_name(client: TestClient, ticked, unticked, outside, aliases, typed, left, kept, kept_aliases):
    ids = _add(client, *ticked, *unticked, *outside)
    for alias in aliases:
        client.post(f"/ingredients/{_id(client, 'ingredients', alias)}/merge/{ids[ticked[0]]}")

    keep, *others = (ids[name] for name in ticked)
    response = _merge(client, keep, *others, name=typed, not_same=tuple(ids[name] for name in unticked))

    assert response.status_code == 200, response.text
    assert sorted(_names_of(client)) == sorted(left)
    row = response.json()["kept"]
    assert row["name"] == kept
    assert _aliases(client, row["id"]) == kept_aliases
    assert set(response.json()["removed_ids"]) == {ids[name] for name in ticked} - {row["id"]}
    not_same = client.get(f"/ingredients/{row['id']}").json()["not_duplicates"]
    assert [pair["name"] for pair in not_same] == unticked


def test_an_unticked_name_is_left_alone_and_not_suggested_again(client: TestClient):
    ids = _add(client, "chili flake", "chilli flake", "chili flakes")
    _merge(client, ids["chilli flake"], ids["chili flake"], not_same=(ids["chili flakes"],))
    assert _names_of(client) == ["chili flakes", "chilli flake"]
    assert _groups(client) == []


def test_a_group_that_contradicts_itself_changes_nothing(client: TestClient):
    ids = _add(client, "scallion", "scallions", "spring onion")
    a, b, c = ids.values()

    assert _merge(client, a, a).status_code == 422
    assert _merge(client, a, b, b).status_code == 422
    assert _merge(client, a, not_same=(a,)).status_code == 422
    assert _merge(client, a, b, not_same=(b,)).status_code == 422
    assert _merge(client, a, c, not_same=(b,), name="Scallions").status_code == 422  # the unticked name
    assert _merge(client, a, 999).status_code == 404

    assert len(_names_of(client)) == 3


def test_a_group_merges_all_or_nothing(client: TestClient, monkeypatch: pytest.MonkeyPatch, lookup_log: Path):
    ids = _add(client, "chilli flake", "chili flake", "flake, chili")
    real = lookups.merge_rows

    def second_fails(db, model, item, into):
        if item.name == "flake, chili":
            raise lookups.AliasConflictError
        real(db, model, item, into)

    monkeypatch.setattr(lookups, "merge_rows", second_fails)
    with pytest.raises(lookups.AliasConflictError):
        _merge(client, *ids.values())

    assert sorted(_names_of(client)) == sorted(ids)
    assert _aliases(client, ids["chilli flake"]) == []
    assert not lookup_log.exists()


## Renaming with "Always match"


@pytest.mark.parametrize("kind", [*KINDS, "authors"])
def test_rename_can_keep_the_old_name(client: TestClient, kind: str):
    row = _id(client, kind, "crushed red pepper flakes")

    response = client.patch(f"/{kind}/{row}", json={"name": "red pepper flake", "keep_old_name": True})

    assert response.status_code == 200
    assert [alias["name"] for alias in response.json()["aliases"]] == ["crushed red pepper flakes"]
    assert client.post(f"/{kind}/", json={"name": "Crushed Red Pepper Flakes"}).status_code == 409  # it matches the row now


@pytest.mark.parametrize(
    ("old", "new", "body"),
    [
        ("crushed red pepper flakes", "red pepper flake", {}),
        ("Tablespoons", "tablespoon", {"keep_old_name": True}),  # the new name already matches it
    ],
)
def test_rename_without_an_alias(client: TestClient, old: str, new: str, body: dict):
    row = _id(client, "ingredients", old)
    assert client.patch(f"/ingredients/{row}", json={"name": new, **body}).status_code == 200
    assert _names_of(client) == [new]
    assert _aliases(client, row) == []


@pytest.mark.parametrize(("old", "others", "status"), [("T", [], 422), ("scallion", ["Scallions"], 409)])
def test_a_refused_alias_undoes_the_rename(client: TestClient, old: str, others: list[str], status: int):
    row = _add(client, old, *others)[old]
    assert client.patch(f"/ingredients/{row}", json={"name": "green onion", "keep_old_name": True}).status_code == status
    assert client.get(f"/ingredients/{row}").json()["name"] == old


## Counts and recipe lines


@pytest.mark.parametrize("kind", KINDS)
def test_recipe_counts_count_a_recipe_once(client: TestClient, kind: str):
    ids = _rows(client, kind, scallion=2, leek=0)
    counts = {row["name"]: row["recipe_count"] for row in client.get(f"/{kind}/").json()}
    assert counts == {"scallion": 2, "leek": 0}
    assert client.get(f"/{kind}/{ids['scallion']}").json()["recipe_count"] == 2


def test_author_and_tag_counts(client: TestClient, cookbook, tag):
    writer = _id(client, "authors", "Melissa Clark")
    book = client.post("/cookbooks/", json={"name": "Dinner in One", "author_id": writer}).json()["id"]
    salt = _id(client, "ingredients", "salt")
    _use(client, "ingredients", salt, 2, author_id=writer, tag_ids=[tag.id])
    _use(client, "ingredients", salt, 3, cookbook_id=book)

    row = client.get(f"/authors/{writer}").json()
    assert (row["recipe_count"], row["cookbook_count"]) == (5, 1)
    assert [(a["name"], a["recipe_count"], a["cookbook_count"]) for a in client.get("/authors/").json()] == [
        ("Ina Garten", 0, 1),
        ("Melissa Clark", 5, 1),
    ]
    assert client.get("/tags/").json() == [{"id": tag.id, "name": "vegetarian", "recipe_count": 2}]


def test_uses_shows_a_few_lines(client: TestClient, cookbook):
    scallion = _id(client, "ingredients", "scallions")
    _use(client, "ingredients", scallion, name="Crispy Rice", cookbook_id=cookbook.id, cookbook_page=42)
    _use(client, "ingredients", scallion, name="Soup")
    _use(client, "ingredients", scallion, name="Salad")

    uses = client.get(f"/ingredients/{scallion}/uses").json()

    assert [use["recipe"]["name"] for use in uses] == ["Crispy Rice", "Crispy Rice", "Soup"]
    assert uses[0]["recipe"]["cookbook"]["name"] == cookbook.name
    assert uses[0]["recipe"]["cookbook_page"] == 42
    assert uses[0]["line"]["ingredient"]["name"] == "scallions"
    assert (uses[2]["recipe"]["cookbook"], uses[2]["recipe"]["cookbook_page"]) == (None, None)
    assert client.get("/ingredients/999/uses").status_code == 404


## The change log


def _log(path: Path) -> list[list[str]]:
    return [line.split("\t")[1:] for line in path.read_text().splitlines()]


def test_every_change_is_logged(client: TestClient, lookup_log: Path):
    ids = _rows(client, scallion=2)
    ids |= _add(client, "green onion", "leek", "leeks", "ramp")
    scallion, green, leek, leeks, ramp = ids.values()

    client.post(f"/ingredients/{scallion}/merge/{green}")
    client.patch(f"/ingredients/{green}", json={"name": "spring\tonion"})
    client.patch(f"/ingredients/{green}", json={"name": "spring\tonion"})  # no change, no line
    _not_same(client, leek, ramp)
    _not_same(client, leek, ramp)  # stored already
    client.delete(f"/ingredients/{leek}/not-duplicates/{ramp}")
    _merge(client, leek, leeks, name="wild leek", not_same=(ramp,))

    assert _log(lookup_log) == [
        ["admin", "ingredient", "merge", "scallion -> green onion", "2 recipes"],
        ["admin", "ingredient", "rename", "green onion -> spring onion", "2 recipes"],
        ["admin", "ingredient", "not the same", "leek / ramp", "0 recipes"],
        ["admin", "ingredient", "not the same removed", "leek / ramp", "0 recipes"],
        ["admin", "ingredient", "merge", "leeks -> leek", "0 recipes"],
        ["admin", "ingredient", "rename", "leek -> wild leek", "0 recipes"],
        ["admin", "ingredient", "not the same", "wild leek / ramp", "0 recipes"],
    ]
    assert lookup_log.read_text().split("\t")[0].endswith("+00:00")


def test_a_log_that_cant_be_written_doesnt_undo_the_change(client: TestClient, lookup_log: Path, caplog: pytest.LogCaptureFixture):
    lookup_log.mkdir()  # opening it to append fails
    ids = _add(client, "scallion", "green onion")

    with caplog.at_level(logging.ERROR):
        assert client.post(f"/ingredients/{ids['scallion']}/merge/{ids['green onion']}").status_code == 200

    assert _names_of(client) == ["green onion"]
    assert "Couldn't write the lookup log" in caplog.text
