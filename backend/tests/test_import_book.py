import json
from pathlib import Path

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.main import app as fastapi_app
from app.models import Author, Cookbook, Ingredient, Recipe, RecipeImportRecord
from scripts import import_book
from tests.test_epub import make_epub, picture, recipe_html
from tests.test_images import files as image_files
from tests.test_imports import message


def draft(name: str, *ingredients: str, **fields) -> dict:
    line = {"amount_numerator": 1, "amount_denominator": 2, "measurement": "cup", "preparation": "chopped", "group": None, "note": None}
    return {
        "name": name,
        "servings": 4,
        "active_cook_time": 10,
        "inactive_cook_time": None,
        "notes": None,
        "author": "Someone Else",
        "ingredients": [{**line, "ingredient": ingredient} for ingredient in ingredients or ("onion",)],
        "requirements": ["Pot"],
        "steps": ["Cook."],
        **fields,
    }


class BookApi:
    """Answers each recipe by the title on its first line: a draft unless `replies` has something else for it."""

    def __init__(self) -> None:
        self.replies: dict[str, dict | int] = {}
        self.titles: list[str] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        title = json.loads(request.content)["messages"][0]["content"].split("\n")[1]
        self.titles.append(title)
        reply = self.replies.get(title, draft(title))
        if isinstance(reply, int):
            return httpx2.Response(reply, json={"type": "error", "error": {"type": "billing_error", "message": "No credit"}})
        return httpx2.Response(200, json=reply if "content" in reply else message(json.dumps(reply)))


RECIPES = ("Soup", "Stew", "Cake")


@pytest.fixture()
def book(tmp_path: Path) -> Path:
    files = {
        "cover.png": picture(600, 900),
        "intro.xhtml": "<h1>Welcome</h1>",
        "a.xhtml": '<a id="page10"></a>' + recipe_html("Soup"),
        "photo.xhtml": '<img src="soup.png"/>',
        "b.xhtml": '<a id="page12"></a>' + recipe_html("Stew"),
        "c.xhtml": '<a id="page14"></a>' + recipe_html("Cake"),
        "tips.xhtml": "<h1>Tips</h1><p>Taste it.</p>",
        "soup.png": picture(2000, 1000),
    }
    contents = [("Welcome", "intro.xhtml"), ("Soup", "a.xhtml"), ("Stew", "b.xhtml"), ("Cake", "c.xhtml"), ("Tips", "tips.xhtml")]
    return make_epub(tmp_path / "dinner.epub", files, contents, cover="cover.png")


@pytest.fixture()
def api(client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> BookApi:
    settings = fastapi_app.dependency_overrides[get_settings]().model_copy(update={"anthropic_api_key": SecretStr("sk-key")})
    monkeypatch.setattr(import_book, "get_settings", lambda: settings)
    monkeypatch.setattr(import_book, "SessionLocal", sessionmaker(bind=db_session.get_bind(), autoflush=False))
    return BookApi()


def run(api: BookApi, book: Path, *args: str) -> None:
    http = httpx2.Client(transport=httpx2.MockTransport(api.handle))
    import_book.main([str(book), "--user", "admin", *args], http)


def count(db: Session, model: type) -> int:
    db.expire_all()
    return db.scalar(select(func.count()).select_from(model)) or 0


def names(client: TestClient) -> list[str]:
    return [recipe["name"] for recipe in client.get("/recipes/").json()]


## The report


def test_the_report_sends_and_saves_nothing(api, book, client: TestClient, db_session: Session, capsys, images_dir, imports_dir):
    run(api, book)
    out = capsys.readouterr().out
    assert "'Dinner' by Ana Roux (a new cookbook)" in out
    assert "Split by toc; recipes found by each layout: toc 3, file 3, title 0" in out
    rows = [line.split() for line in out.splitlines()]
    assert ["2", "import", "Soup", "69", "chars", "p.", "10", "soup.png"] in rows
    assert ["3", "import", "Stew", "69", "chars", "p.", "12", "no", "photo"] in rows
    assert ["5", "-", "Tips", "14", "chars", "p.", "14", "no", "photo"] in rows
    assert "3 to import, 0 already saved, 2 left out" in out
    assert "Add --run" in out
    assert api.titles == [] and names(client) == []
    assert count(db_session, Cookbook) == count(db_session, Author) == count(db_session, RecipeImportRecord) == 0
    assert not images_dir.exists() and not imports_dir.exists()


def test_correcting_the_split(api, book, client: TestClient, capsys):
    run(api, book, "--skip", "2,3", "--include", "5", "--run")
    assert api.titles == ["Cake", "Tips"]
    assert names(client) == ["Cake", "Tips"]


def test_photos_and_split_options(api, book, capsys):
    run(api, book, "--split", "file", "--photos", "before")
    rows = [line.split() for line in capsys.readouterr().out.splitlines()]
    assert ["4", "import", "Stew", "69", "chars", "p.", "12", "soup.png"] in rows  # the photo's own file is piece 3


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (["--skip", "99", "--include", "1,98"], "no piece 98, 99"),
        (["--user", "nobody"], "no user 'nobody'"),
    ],
)
def test_wrong_options(api, book, args: list[str], error: str):
    with pytest.raises(SystemExit, match=error):
        run(api, book, *args)


def test_a_file_that_is_no_epub(api, tmp_path: Path):
    for path in (tmp_path / "gone.epub", tmp_path / "bad.epub"):
        (tmp_path / "bad.epub").write_bytes(b"x")
        with pytest.raises(SystemExit, match=path.name):
            run(api, path)


def test_running_needs_a_key(api, book, monkeypatch: pytest.MonkeyPatch):
    without = import_book.get_settings().model_copy(update={"anthropic_api_key": None})
    monkeypatch.setattr(import_book, "get_settings", lambda: without)
    run(api, book)  # the report doesn't
    with pytest.raises(SystemExit, match="RECIPES_ANTHROPIC_API_KEY"):
        run(api, book, "--run")


def test_a_book_without_a_title_or_author(api, tmp_path: Path, capsys):
    path = make_epub(tmp_path / "b.epub", {"a.xhtml": recipe_html("Soup")}, author=None)
    with pytest.raises(SystemExit, match="give them with --title and --author"):
        run(api, path)
    run(api, path, "--author", "Ana Roux")
    assert "'Dinner' by Ana Roux" in capsys.readouterr().out


## Saving


def test_imports_a_book(api, book, client: TestClient, images_dir: Path, capsys):
    client.post("/ingredients/", json={"name": "Yellow Onion"})
    api.replies["Soup"] = draft("Soup", "yellow onions", "gochujang", "gochujang", notes="Keeps.")
    api.replies["Stew"] = draft("Stew", "Gochujang")
    api.replies["Cake"] = draft("Cake", "flour", ingredients=[{**draft("")["ingredients"][0], "preparation": " ", "group": "", "note": ""}])
    run(api, book, "--run")

    out = capsys.readouterr().out
    assert "3 saved, 0 skipped (already saved), 0 failed" in out
    assert "Cost: $0.03" in out  # 3 x $0.009
    assert "New names: 2 ingredients, 1 measurements, 1 preparations" in out  # gochujang and onion; cup; chopped

    cookbooks = client.get("/cookbooks/").json()
    assert [(c["name"], c["author"]["name"], c["recipe_count"]) for c in cookbooks] == [("Dinner", "Ana Roux", 3)]
    soup, stew, cake = (client.get(f"/recipes/{r['id']}").json() for r in client.get("/recipes/").json())
    assert (soup["name"], soup["cookbook"]["id"], soup["cookbook_page"], soup["author"]) == ("Soup", cookbooks[0]["id"], 10, None)
    assert soup["notes"] == "Keeps." and soup["servings"] == 4
    assert [step["text"] for step in soup["steps"]] == ["Cook."] and [r["name"] for r in soup["requirements"]] == ["Pot"]
    onion, gochujang, again = (line["ingredient"] for line in soup["recipe_ingredients"])
    assert onion["name"] == "Yellow Onion"
    assert gochujang["id"] == again["id"] == stew["recipe_ingredients"][0]["ingredient"]["id"]
    assert [cake["recipe_ingredients"][0][key] for key in ("preparation", "group", "note")] == [None, None, None]

    assert client.get(f"/images/{soup['image']}.jpg").status_code == 200
    assert stew["image"] is None
    cover = cookbooks[0]["image"]
    assert image_files(images_dir) == {f"{name}{suffix}.jpg" for name in (soup["image"], cover) for suffix in ("", "-thumb")}

    imported = client.get(f"/imports/{soup['source_import']['id']}").json()
    assert (imported["source"], imported["book_file"], imported["original_parts"]) == ("cookbook", "dinner.epub", 2)
    assert imported["recipe"]["name"] == "Soup" and imported["cost_usd"] == pytest.approx(0.009)
    assert imported["text"].startswith("Soup\n1 cups item 1")


def test_uses_an_existing_cookbook_and_author(api, book, client: TestClient, images_dir: Path):
    """The author through an alias, the title in other capitals; a cookbook the user made keeps its (missing) cover."""
    author = client.post("/authors/", json={"name": "A. Roux"}).json()
    client.patch(f"/authors/{author['id']}", json={"name": "Anna Roux", "keep_old_name": True})
    cookbook = client.post("/cookbooks/", json={"name": "Weeknights", "author_id": author["id"]}).json()
    run(api, book, "--run", "--title", "WEEKNIGHTS", "--author", "a. ROUX", "--limit", "1")
    (stored,) = client.get("/cookbooks/").json()
    assert (stored["id"], stored["recipe_count"], stored["image"]) == (cookbook["id"], 1, None)
    assert len(client.get("/authors/").json()) == 1


def test_a_picture_that_cannot_be_read_is_left_out(api, tmp_path: Path, client: TestClient, capsys):
    cut = picture(400, 400, "JPEG")
    files = {"cover.png": b"broken", "a.xhtml": recipe_html("Soup"), "p.xhtml": '<img src="s.jpg"/>', "s.jpg": cut[: len(cut) // 2]}
    run(api, make_epub(tmp_path / "b.epub", files, cover="cover.png"), "--run", "--split", "file")
    assert "left out a picture that can't be read (OEBPS/s.jpg)" in capsys.readouterr().out
    (recipe,) = client.get("/recipes/").json()
    assert recipe["image"] is None and client.get("/cookbooks/").json()[0]["image"] is None


## Running again


def test_picks_up_where_a_run_stopped(api, book, client: TestClient, capsys):
    api.replies["Stew"] = 400
    with pytest.raises(SystemExit, match=r"Stopped at 3 Stew.*No credit"):
        run(api, book, "--run")
    out = capsys.readouterr().out
    assert "1 saved, 0 skipped (already saved), 0 failed" in out
    assert names(client) == ["Soup"]

    api.replies.clear()
    api.titles.clear()
    run(api, book, "--run")
    assert api.titles == ["Stew", "Cake"]
    assert names(client) == ["Soup", "Stew", "Cake"]
    assert "2 saved, 1 skipped (already saved), 0 failed" in capsys.readouterr().out
    assert len(client.get("/cookbooks/").json()) == 1

    run(api, book)
    out = capsys.readouterr().out
    assert "0 to import, 3 already saved, 2 left out" in out and "already in the app" in out


def test_a_deleted_recipe_is_read_again(api, book, client: TestClient):
    run(api, book, "--run")
    stew = next(r for r in client.get("/recipes/").json() if r["name"] == "Stew")
    client.delete(f"/recipes/{stew['id']}")
    api.titles.clear()
    run(api, book, "--run")
    assert api.titles == ["Stew"]


def test_a_run_that_saves_nothing_leaves_no_cookbook(api, book, client: TestClient, db_session: Session):
    api.replies = {title: draft(title, steps=[]) for title in RECIPES}
    run(api, book, "--run")
    assert count(db_session, Cookbook) == count(db_session, Author) == 0
    api.replies.clear()
    run(api, book, "--run")
    assert [c["recipe_count"] for c in client.get("/cookbooks/").json()] == [3]


def test_a_later_run_keeps_the_layout_and_cookbook(api, book, client: TestClient, capsys):
    run(api, book, "--run", "--limit", "1", "--split", "file")
    api.titles.clear()
    capsys.readouterr()
    for args, error in (
        (["--split", "toc"], "imported with --split file"),
        (["--title", "One-Pan Dinners"], "already under 'Dinner' by Ana Roux"),
        (["--author", "A. Roux"], "already under 'Dinner' by Ana Roux"),
    ):
        with pytest.raises(SystemExit, match=error):
            run(api, book, "--run", *args)
    assert api.titles == [] and len(client.get("/cookbooks/").json()) == 1

    # Renamed in the app since: the book still finds it.
    cookbook = client.get("/cookbooks/").json()[0]
    client.patch(f"/cookbooks/{cookbook['id']}", json={"name": "Supper"})
    run(api, book, "--run", "--title", "supper", "--author", "ana roux")
    assert "Split by file" in capsys.readouterr().out
    assert [(c["name"], c["recipe_count"]) for c in client.get("/cookbooks/").json()] == [("Supper", 3)]


## Failures


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (message("", stop_reason="refusal"), "Claude couldn't read a recipe from it"),
        (message("{", stop_reason="max_tokens"), "too long to read in one go"),
        (draft("Stew", "gochujang", steps=[]), "no ingredients or no steps"),
        (draft("Stew", ingredients=[]), "no ingredients or no steps"),
        (draft("Stew", "gochujang", " "), "an ingredient line has no ingredient"),
        (draft("Stew", "gochujang", servings=0), "servings: Input should be greater than or equal to 1"),
        (draft("soup", "gochujang"), "the cookbook already has a recipe named 'soup'"),
    ],
)
def test_a_bad_recipe_is_reported_and_the_rest_imported(
    api, book, client: TestClient, db_session: Session, images_dir: Path, capsys, reply: dict, reason: str
):
    api.replies["Stew"] = reply
    run(api, book, "--run")
    out = capsys.readouterr().out
    assert f"3 Stew: {reason}" in out
    assert "2 saved, 0 skipped (already saved), 1 failed" in out
    assert "Cost: $0.03" in out  # what the failed one cost too
    assert "New names: 1 ingredients" in out
    assert names(client) == ["Soup", "Cake"]
    # Nothing of the failed one is left behind, but its cost is.
    assert db_session.scalars(select(Ingredient.name)).all() == ["onion"]
    assert len(image_files(images_dir)) == 4  # Soup's and the cover's
    assert [(row["saved"], row["source"]) for row in client.get("/imports/").json()] == [
        (True, "cookbook"),
        (False, "cookbook"),
        (True, "cookbook"),
    ]


## The check


# What recipe_html("Soup") says.
ITEMS = [
    {**draft("")["ingredients"][0], "amount_numerator": n, "amount_denominator": 1, "ingredient": f"item {n}", "preparation": None}
    for n in range(1, 5)
]


def matching(title: str, *changed: dict) -> dict:
    return draft(title, ingredients=[*ITEMS[: 4 - len(changed)], *changed], steps=["Cook it."])


def test_lists_the_recipes_it_flagged(api, book, client: TestClient, capsys):
    api.replies = {title: matching(title) for title in RECIPES}
    api.replies["Stew"] = matching("Stew", {**ITEMS[3], "amount_numerator": 5})
    run(api, book, "--run")
    out = capsys.readouterr().out
    assert "3 saved" in out and names(client) == list(RECIPES)
    assert "Checked against the book: 1 flagged, 0 couldn't be checked" in out
    assert "  3 Stew\n    another amount: book: 4 cups item 4 | saved: 5 cup item 4\n" in out


def test_nothing_to_flag(api, book, capsys):
    api.replies = {title: matching(title) for title in RECIPES}
    run(api, book, "--run")
    assert "Checked against the book: 0 flagged, 0 couldn't be checked\nCost" in capsys.readouterr().out


def test_a_stopped_run_lists_them_too(api, book, capsys):
    api.replies = {"Soup": matching("Soup", ITEMS[3], {**ITEMS[0], "ingredient": "sugar"}), "Stew": 400}
    with pytest.raises(SystemExit):
        run(api, book, "--run")
    out = capsys.readouterr().out
    assert "1 flagged" in out and "  2 Soup\n    " in out


def test_a_model_without_a_price(api, book, capsys):
    api.replies["Soup"] = message(json.dumps(draft("Soup")), model="claude-next")
    run(api, book, "--run")
    assert "Cost: $0.02, and 1 reads of a model with no known price" in capsys.readouterr().out


## The original


def test_serves_the_text_and_the_html_as_text(api, book, client: TestClient, imports_dir: Path, db_session: Session):
    run(api, book, "--run", "--limit", "1")
    row = db_session.scalars(select(RecipeImportRecord)).one()
    assert (row.book_piece, len(row.book_sha256 or "")) == ("toc-2", 64)
    assert db_session.scalars(select(Recipe.id)).one() == row.recipe_id
    assert row.draft == draft("Soup")
    text, html = (client.get(f"/imports/{row.id}/original/{part}") for part in (0, 1))
    assert text.text.startswith("Soup\n1 cups item 1") and "<h1>Soup</h1>" in html.text
    assert text.headers["content-type"] == html.headers["content-type"] == "text/plain; charset=utf-8"
    assert client.get(f"/imports/{row.id}/original/2").status_code == 404
    assert {path.suffix for path in imports_dir.iterdir()} == {".txt", ".html"}
