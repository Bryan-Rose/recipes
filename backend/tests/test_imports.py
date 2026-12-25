import base64
import json
import logging
import re
from pathlib import Path

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app as fastapi_app
from app.models import RecipeImportRecord
from app.routers.imports import CLAUDE_TIMEOUT_SECONDS, get_fetch_transport, get_import_client
from app.services import fetch
from tests.test_images import upload

DRAFT = {
    "name": "Pancakes",
    "servings": 4,
    "active_cook_time": 20,
    "inactive_cook_time": None,
    "notes": "Rest the batter overnight.",
    "author": "Ana Roux",
    "ingredients": [
        {
            "amount_numerator": 3,
            "amount_denominator": 2,
            "measurement": "cup",
            "ingredient": "flour",
            "preparation": "sifted",
            "group": "Batter",
            "note": "1-1 1/2 cups",
        },
    ],
    "requirements": ["Frying pan"],
    "steps": ["Mix.", "Fry."],
}


JPEG = base64.b64encode(b"\xff\xd8\xff\xe0 page one").decode()
JPEG_2 = base64.b64encode(b"\xff\xd8\xff\xe0 page two").decode()


def message(text: str, stop_reason: str = "end_turn", model: str = "claude-sonnet-5-6", **usage) -> dict:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 2000, "output_tokens": 500, **usage},
    }


class FakeApi:
    """The real SDK over a mock transport, so request building and response parsing are exercised."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.status = 200
        self.body: dict = message(json.dumps(DRAFT))

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        return httpx2.Response(self.status, json=self.body)


@pytest.fixture()
def fake_api(client: TestClient):
    fake = FakeApi()
    sdk = anthropic.Anthropic(api_key="test", max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(fake.handle)))
    fastapi_app.dependency_overrides[get_import_client] = lambda: sdk
    return fake


def test_returns_the_parsed_draft(client: TestClient, fake_api: FakeApi):
    response = client.post("/imports/text", json={"text": "Pancakes\n1 1/2 cups flour"})
    assert response.status_code == 200
    # Sonnet 5.6: 2000 x $2/M + 500 x $10/M.
    usage = {"model": "claude-sonnet-5-6", "input_tokens": 2000, "output_tokens": 500, "cost_usd": pytest.approx(0.009)}
    unmatched = {"ingredient_id": None, "measurement_id": None, "preparation_id": None}
    assert response.json() == {
        **DRAFT,
        "author_id": None,
        "ingredients": [{**line, **unmatched} for line in DRAFT["ingredients"]],
        "usage": usage,
        "image": None,
        "import_id": response.json()["import_id"],
    }


def test_reads_the_last_text_block(client: TestClient, fake_api: FakeApi):
    """Sonnet 5.6 can leave unfinished JSON in an earlier block."""
    fake_api.body["content"].insert(0, {"type": "text", "text": '{"name": "Panc'})
    assert client.post("/imports/text", json={"text": "Pancakes"}).json()["name"] == "Pancakes"


def test_request_says_which_amounts_are_exact(client: TestClient, fake_api: FakeApi):
    """Claude rounded 1¾ up to 2, taking 7/4 for an amount the app can't store."""
    client.post("/imports/text", json={"text": "Pancakes"})
    system = fake_api.requests[0]["system"]
    assert '"1 3/4" is 7/4' in system and "All of these are exact." in system
    assert "Only when an amount has no exact fraction above" in system


def test_request_says_not_to_add_amounts_up(client: TestClient, fake_api: FakeApi):
    """Claude made "¼ cup plus 3 tablespoons" of oil 4¾ cups."""
    client.post("/imports/text", json={"text": "Pancakes"})
    system = fake_api.requests[0]["system"]
    assert "Never add amounts up." in system and "becomes two entries of the same ingredient" in system


def test_request_has_no_stored_names(client: TestClient, fake_api: FakeApi):
    for kind, name in [("ingredients", "green onion"), ("measurements", "cup"), ("preparations", "minced")]:
        client.post(f"/{kind}/", json={"name": name})
    client.post("/authors/", json={"name": "Pia Lund"})
    client.post("/tags/", json={"name": "weeknight"})
    client.post("/imports/text", json={"text": "Pancakes\n1 1/2 cups flour"})
    (sent,) = fake_api.requests
    assert sent["model"] == "claude-sonnet-5-6"
    assert sent["fallbacks"] == "default"
    assert sent["messages"][0]["content"] == "<recipe>\nPancakes\n1 1/2 cups flour\n</recipe>"
    request = json.dumps(sent)
    for name in ("green onion", '"cup"', "minced", "Pia Lund", "weeknight"):
        assert name not in request


def test_request_is_the_same_whatever_the_collection_holds(client: TestClient, fake_api: FakeApi, ingredient, measurement, author, tag):
    client.post("/imports/text", json={"text": "Pancakes"})
    for kind in ("ingredients", "measurements", "authors", "tags"):
        for row in client.get(f"/{kind}/").json():
            client.delete(f"/{kind}/{row['id']}")
    client.post("/imports/text", json={"text": "Pancakes"})
    full, empty = fake_api.requests
    assert full == empty


def test_prompt_keeps_notes_to_cooking_and_serving(client: TestClient, fake_api: FakeApi):
    client.post("/imports/text", json={"text": "Pancakes"})
    (system,) = [line for line in fake_api.requests[0]["system"].splitlines() if line.startswith("- notes:")]
    assert "only text that changes how the recipe is made or served" in system
    for kept in ("substitutions", "make-ahead and storage", "serving suggestions", "doneness cues"):
        assert kept in system
    for dropped in ("background, stories, the author's anecdotes, history", "headnote", "blog post"):
        assert dropped in system
    assert "Then the lines above" in system


def test_prompt_names_units_in_full_and_pieces_by_the_piece(client: TestClient, fake_api: FakeApi):
    client.post("/imports/text", json={"text": "Pancakes"})
    system = " ".join(fake_api.requests[0]["system"].split())
    assert 'full, lowercase, singular word, never an abbreviation: "tbsp" is "tablespoon"' in system
    assert 'A capital "T" is "tablespoon" and a small "t" is "teaspoon"' in system
    assert '"3 cloves garlic" is 3, "clove", "garlic"' in system
    assert '"2 large eggs" is 2, "whole", "egg"' in system
    assert "existing" not in system and "tags" not in system


def test_prompt_keeps_a_containers_size_in_the_measurement(client: TestClient, fake_api: FakeApi):
    """Claude made "1 (14.5-ounce) can" a plain "can", with the size only in the note."""
    client.post("/imports/text", json={"text": "Pancakes"})
    system = " ".join(fake_api.requests[0]["system"].split())
    assert '"1 (14 1/2 oz) can diced tomatoes" is 1, "14.5-ounce can", "diced tomatoes"' in system
    assert 'is 1, "14-ounce package", "silken tofu", note "12- to 14-ounce"' in system
    assert '"1 package romaine hearts (6 to 8 ounces), chopped" is 8, "ounce", "romaine heart"' in system


def test_prompt_keeps_ingredient_names_to_what_you_buy(client: TestClient, fake_api: FakeApi):
    client.post("/imports/text", json={"text": "Pancakes"})
    system = " ".join(fake_api.requests[0]["system"].split())
    assert '"Fresh mozzarella" is "mozzarella" with note "fresh"' in system
    assert '"fresh basil leaves, chopped" is "basil", preparation "chopped", note "fresh, leaves"' in system
    assert '"zest of 1 lemon" is "lemon", preparation "zested"; "juice of 1 lemon" is "lemon", preparation "juiced"' in system
    assert '"parmesan", not "parmesan cheese"' in system
    assert 'name the first option and put the rest in note: "chicken stock", note "or vegetable stock"' in system


def test_prompt_keeps_preparations_short(client: TestClient, fake_api: FakeApi):
    client.post("/imports/text", json={"text": "Pancakes"})
    system = " ".join(fake_api.requests[0]["system"].split())
    assert "one main step done to the ingredient, in the line's own words" in system
    assert '"halved lengthwise and thinly sliced into half moons" is "thinly sliced", note "halved lengthwise' in system
    assert '"finely grated or pressed" is "finely grated", note "or pressed"' in system
    assert '"peeled and chopped" is "chopped"' in system
    assert 'Never add a word such as "finely"' in system


def test_model_comes_from_settings(client: TestClient, fake_api: FakeApi, imports_dir: Path):
    fastapi_app.dependency_overrides[get_settings] = lambda: Settings(import_model="claude-haiku-5-5", imports_dir=imports_dir)
    client.post("/imports/text", json={"text": "Pancakes"})
    assert fake_api.requests[0]["model"] == "claude-haiku-5-5"


@pytest.mark.parametrize(
    ("text", "stop_reason"),
    [
        ("", "refusal"),
        (json.dumps(DRAFT), "refusal"),
        # Finished normally, but the reply isn't JSON or doesn't fit the schema.
        ("Here is the recipe:", "end_turn"),
        (json.dumps({k: v for k, v in DRAFT.items() if k != "name"}), "end_turn"),
    ],
)
def test_unfinished_parse_is_422(client: TestClient, fake_api: FakeApi, text: str, stop_reason: str):
    fake_api.body = message(text, stop_reason)
    response = client.post("/imports/text", json={"text": "Pancakes"})
    assert response.status_code == 422
    assert response.json() == {"detail": "Couldn't read a recipe from that"}


def test_cut_off_reply_says_too_long(client: TestClient, fake_api: FakeApi, caplog: pytest.LogCaptureFixture):
    fake_api.body = message('{"name": "Pan', "max_tokens")
    with caplog.at_level(logging.INFO, logger="app"):
        response = client.post("/imports/text", json={"text": "Pancakes"})
    assert response.status_code == 422
    assert response.json() == {"detail": "That's too long to read in one go; try sending less of it"}
    assert "cut off" in caplog.text


def test_api_error_is_502_without_its_message(client: TestClient, fake_api: FakeApi):
    fake_api.status = 401
    fake_api.body = {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}
    response = client.post("/imports/text", json={"text": "Pancakes"})
    assert response.status_code == 502
    assert "api-key" not in response.text


@pytest.mark.parametrize("key", [None, "", "  "])
def test_without_a_key_is_503(client: TestClient, key: str | None):
    settings = Settings(anthropic_api_key=key)  # pyright: ignore[reportArgumentType]
    fastapi_app.dependency_overrides[get_settings] = lambda: settings
    assert settings.import_enabled is False
    assert client.post("/imports/text", json={"text": "Pancakes"}).status_code == 503


def test_key_makes_a_client(client: TestClient):
    settings = Settings(anthropic_api_key="sk-test", anthropic_base_url="http://mock:9000")  # pyright: ignore[reportArgumentType]
    sdk = get_import_client(settings)
    assert sdk.api_key == "sk-test"
    assert str(sdk.base_url).startswith("http://mock:9000")
    assert sdk.max_retries == 0
    assert get_import_client(settings) is sdk  # reused, not rebuilt per request


def test_url_import_fits_in_nginx_read_timeout():
    # Otherwise the browser gets a 504 for a parse that finishes, and is billed, anyway.
    conf = (Path(__file__).parents[2] / "frontend" / "nginx.conf").read_text()
    match = re.search(r"proxy_read_timeout (\d+)s;", conf)
    assert match is not None
    overrun = fetch.READ_TIMEOUT_SECONDS  # the last socket read of each fetch
    total = fetch.DEADLINE_SECONDS + overrun + CLAUDE_TIMEOUT_SECONDS + fetch.IMAGE_DEADLINE_SECONDS + overrun
    assert total < int(match[1])


def test_text_may_be_exactly_the_limit(client: TestClient, fake_api: FakeApi):
    assert client.post("/imports/text", json={"text": "x" * 20_000}).status_code == 200


@pytest.mark.parametrize("text", ["", "   ", "x" * 20_001])
def test_text_must_be_present_and_bounded(client: TestClient, fake_api: FakeApi, text: str):
    assert client.post("/imports/text", json={"text": text}).status_code == 422
    assert fake_api.requests == []


@pytest.mark.parametrize(
    ("path", "body"),
    [("/imports/text", {"text": "Pancakes"}), ("/imports/photos", {"photos": [JPEG]}), ("/imports/url", {"url": "https://example.com/"})],
)
def test_requires_login(client: TestClient, path: str, body: dict):
    client.cookies.clear()
    assert client.post(path, json=body).status_code == 401


def test_auth_config_says_whether_import_is_on(client: TestClient):
    fastapi_app.dependency_overrides[get_settings] = lambda: Settings(anthropic_api_key=None)
    assert client.get("/auth/config").json()["recipe_import"] is False
    fastapi_app.dependency_overrides[get_settings] = lambda: Settings(anthropic_api_key="k")  # pyright: ignore[reportArgumentType]
    assert client.get("/auth/config").json()["recipe_import"] is True


def test_asks_for_the_draft_schema(client: TestClient, fake_api: FakeApi):
    client.post("/imports/text", json={"text": "Pancakes"})
    config = fake_api.requests[0]["output_config"]
    assert config["effort"] == "medium"
    assert config["format"]["type"] == "json_schema"
    schema = config["format"]["schema"]
    assert set(schema["required"]) >= {"name", "ingredients", "steps"}
    assert "tags" not in schema["properties"]
    assert "ingredient_id" not in json.dumps(schema)  # Claude names things; the server matches them


def line(**names) -> dict:
    return {**DRAFT["ingredients"][0], "preparation": None, **names}


def test_draft_names_are_matched_to_existing_rows(client: TestClient, fake_api: FakeApi):
    ids = {
        kind: client.post(f"/{kind}/", json={"name": name}).json()["id"]
        for kind, name in [("ingredients", "onion"), ("measurements", "cup"), ("preparations", "finely chopped"), ("authors", "Ana Roux")]
    }
    flour = client.post("/ingredients/", json={"name": "all-purpose flour"}).json()["id"]
    jalapeno = client.post("/ingredients/", json={"name": "jalapeño"}).json()["id"]
    lines = [
        line(ingredient="Onions", measurement="cups", preparation="Finely-Chopped"),
        line(ingredient="all purpose flour", measurement="cup"),
        line(ingredient="jalapenos", measurement="cup"),
        line(ingredient="gochujang", measurement="tablespoon"),
    ]
    fake_api.body = message(json.dumps({**DRAFT, "author": "ana roux", "ingredients": lines}))
    body = client.post("/imports/text", json={"text": "Soup"}).json()
    got = [(it["ingredient"], it["ingredient_id"], it["measurement_id"], it["preparation_id"]) for it in body["ingredients"]]
    assert got == [
        ("Onions", ids["ingredients"], ids["measurements"], ids["preparations"]),
        ("all purpose flour", flour, ids["measurements"], None),
        ("jalapenos", jalapeno, ids["measurements"], None),
        ("gochujang", None, None, None),
    ]
    assert (body["author"], body["author_id"]) == ("ana roux", ids["authors"])
    assert "tags" not in body


def test_matching_is_nothing_looser(client: TestClient, fake_api: FakeApi):
    client.post("/ingredients/", json={"name": "onion"})
    client.post("/authors/", json={"name": "Ana Roux"})
    fake_api.body = message(json.dumps({**DRAFT, "author": "Ana Rouxe", "ingredients": [line(ingredient="yellow onion")]}))
    body = client.post("/imports/text", json={"text": "Soup"}).json()
    assert body["ingredients"][0]["ingredient_id"] is None
    assert body["author_id"] is None


def test_cost_is_logged_even_without_a_draft(client: TestClient, fake_api: FakeApi, caplog: pytest.LogCaptureFixture):
    fake_api.body = message("", "refusal")
    with caplog.at_level(logging.INFO, logger="app"):
        client.post("/imports/text", json={"text": "Pancakes"})
    assert "Recipe import by admin: claude-sonnet-5-6, 2000 input + 500 output tokens, cost $0.0090, no draft" in caplog.text


def test_fallback_runs_are_priced_per_model(client: TestClient, fake_api: FakeApi):
    iterations = [
        {"type": "message", "model": None, "input_tokens": 1000, "output_tokens": 100},
        {"type": "fallback_message", "model": "claude-opus-5-6", "input_tokens": 1000, "output_tokens": 400},
    ]
    # Top-level counts that differ from the runs' sums, to pin which source is reported.
    fake_api.body = message(json.dumps(DRAFT), model="claude-opus-5-6", iterations=iterations, input_tokens=7, output_tokens=7)
    usage = client.post("/imports/text", json={"text": "Pancakes"}).json()["usage"]
    # (1000 x 2 + 100 x 10) + (1000 x 4 + 400 x 20), per million.
    assert usage == {"model": "claude-opus-5-6", "input_tokens": 2000, "output_tokens": 500, "cost_usd": pytest.approx(0.015)}


def test_unpriced_model_has_no_cost(client: TestClient, fake_api: FakeApi, caplog: pytest.LogCaptureFixture):
    fake_api.body = message(json.dumps(DRAFT), model="claude-future-9")
    with caplog.at_level(logging.INFO, logger="app"):
        usage = client.post("/imports/text", json={"text": "Pancakes"}).json()["usage"]
    assert usage["cost_usd"] is None
    assert "cost unknown" in caplog.text


def test_photos_go_in_order_before_the_request(client: TestClient, fake_api: FakeApi, ingredient):
    response = client.post("/imports/photos", json={"photos": [JPEG, JPEG_2]})
    assert response.status_code == 200
    assert response.json()["name"] == "Pancakes"
    (sent,) = fake_api.requests
    *images, request = sent["messages"][0]["content"]
    assert images == [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": p}} for p in (JPEG, JPEG_2)]
    assert request == {"type": "text", "text": "The recipe is in the photos above."}


def test_photos_share_the_error_handling(client: TestClient, fake_api: FakeApi):
    fake_api.body = message("", "refusal")
    response = client.post("/imports/photos", json={"photos": [JPEG]})
    assert response.json() == {"detail": "Couldn't read a recipe from that"}


@pytest.mark.parametrize(
    "photos",
    [
        [],
        [JPEG] * 5,
        ["not base64!"],
        ["/9j/é"],  # non-ASCII
        [base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()],  # base64, but not a JPEG
        ["/9j/" + "A" * 5_000_000],  # a JPEG header, but over the size limit
    ],
)
def test_photos_must_be_one_to_four_jpegs(client: TestClient, fake_api: FakeApi, photos: list[str]):
    assert client.post("/imports/photos", json={"photos": photos}).status_code == 422
    assert fake_api.requests == []


def test_four_photos_are_allowed(client: TestClient, fake_api: FakeApi):
    assert client.post("/imports/photos", json={"photos": [JPEG] * 4}).status_code == 200


@pytest.mark.parametrize("photo", ["not base64!", "/9j/é"])
def test_bad_photo_says_what_is_expected(client: TestClient, fake_api: FakeApi, photo: str):
    (error,) = client.post("/imports/photos", json={"photos": [photo]}).json()["detail"]
    assert "must be a base64 JPEG" in error["msg"]


RECIPE_PAGE = '<html><script type="application/ld+json">{"@type": "Recipe", "name": "Web pancakes"}</script><p>Story</p></html>'
PICTURE = b"\x89PNG pancakes"


@pytest.fixture()
def recipe_site(monkeypatch: pytest.MonkeyPatch) -> list[httpx2.Request]:
    """example.com, on a public address, serving RECIPE_PAGE at /, PICTURE at /pancakes.png, and nothing else."""
    requests: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if request.url.path == "/pancakes.png":
            return httpx2.Response(200, content=PICTURE, headers={"content-type": "image/png"})
        return httpx2.Response(200, html=RECIPE_PAGE) if request.url.path == "/" else httpx2.Response(404)

    monkeypatch.setattr(fetch.socket, "getaddrinfo", lambda host, port, **_: [(2, 1, 6, "", ("93.184.215.14", port))])
    fastapi_app.dependency_overrides[get_fetch_transport] = lambda: httpx2.MockTransport(handle)
    return requests


def test_url_sends_the_pages_recipe_to_claude(client: TestClient, fake_api: FakeApi, recipe_site):
    response = client.post("/imports/url", json={"url": "https://example.com/"})
    assert response.status_code == 200
    assert response.json()["name"] == "Pancakes"
    prompt = fake_api.requests[0]["messages"][0]["content"]
    assert '"name": "Web pancakes"' in prompt
    assert "Story" not in prompt


@pytest.mark.parametrize(
    ("og_image", "expected"),
    [("/pancakes.png", base64.b64encode(PICTURE).decode()), ("/gone.png", None), ("/", None), (None, None)],
)
def test_url_import_sends_the_pages_picture(
    client: TestClient, fake_api: FakeApi, recipe_site, monkeypatch: pytest.MonkeyPatch, og_image: str | None, expected: str | None
):
    """The picture is fetched when the page names one, and left out (not a failure) when it isn't an image."""
    page = RECIPE_PAGE if og_image is None else f'<meta property="og:image" content="{og_image}">{RECIPE_PAGE}'
    monkeypatch.setattr(f"{__name__}.RECIPE_PAGE", page)
    response = client.post("/imports/url", json={"url": "https://example.com/"})
    assert response.status_code == 200
    assert response.json()["image"] == expected
    assert len(recipe_site) == (1 if og_image is None else 2)


def test_url_import_skips_a_picture_on_a_private_address(
    client: TestClient, fake_api: FakeApi, recipe_site, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(f"{__name__}.RECIPE_PAGE", f'<meta property="og:image" content="http://internal/x.png">{RECIPE_PAGE}')
    public = fetch.socket.getaddrinfo
    monkeypatch.setattr(
        fetch.socket,
        "getaddrinfo",
        lambda host, port, **kw: [(2, 1, 6, "", ("10.0.0.5", port))] if host == "internal" else public(host, port, **kw),
    )
    response = client.post("/imports/url", json={"url": "https://example.com/"})
    assert response.status_code == 200
    assert response.json()["image"] is None
    assert [r.headers["host"] for r in recipe_site] == ["example.com"]


def test_url_that_cannot_be_fetched_is_422_without_calling_claude(client: TestClient, fake_api: FakeApi, recipe_site):
    response = client.post("/imports/url", json={"url": "https://example.com/gone"})
    assert response.status_code == 422
    assert response.json() == {"detail": "Couldn't open that page: the site answered 404. Try pasting the recipe text."}
    assert fake_api.requests == []


def test_private_url_is_refused_unless_configured(
    client: TestClient, fake_api: FakeApi, recipe_site, monkeypatch: pytest.MonkeyPatch, imports_dir: Path
):
    monkeypatch.setattr(fetch.socket, "getaddrinfo", lambda host, port, **_: [(2, 1, 6, "", ("10.0.0.5", port))])
    assert "isn't a public web address" in client.post("/imports/url", json={"url": "https://example.com/"}).json()["detail"]
    settings = Settings(anthropic_api_key="test", import_fetch_private=True, imports_dir=imports_dir)  # pyright: ignore[reportArgumentType]
    fastapi_app.dependency_overrides[get_settings] = lambda: settings
    assert client.post("/imports/url", json={"url": "https://example.com/"}).status_code == 200


def test_url_import_off_fetches_nothing(client: TestClient, recipe_site):
    fastapi_app.dependency_overrides[get_settings] = lambda: Settings(anthropic_api_key=None)
    assert client.post("/imports/url", json={"url": "https://example.com/"}).status_code == 503
    assert recipe_site == []


@pytest.mark.parametrize("url", ["", "example.com", "javascript:alert(1)", "https://example.com/" + "x" * 2_000])
def test_url_must_be_a_web_link(client: TestClient, fake_api: FakeApi, recipe_site, url: str):
    assert client.post("/imports/url", json={"url": url}).status_code == 422
    assert recipe_site == []


def test_empty_page_is_422(client: TestClient, fake_api: FakeApi, monkeypatch: pytest.MonkeyPatch, recipe_site):
    monkeypatch.setattr(fetch, "page_text", lambda html: "")
    assert client.post("/imports/url", json={"url": "https://example.com/"}).json() == {"detail": "Couldn't read a recipe from that"}
    assert fake_api.requests == []


## History


@pytest.mark.parametrize(
    ("body", "outcome"),
    [(message(json.dumps(DRAFT)), "draft"), (message("", "refusal"), "no_draft"), (message('{"name": "Pan', "max_tokens"), "cut_off")],
)
def test_every_parse_is_stored(client: TestClient, fake_api: FakeApi, body: dict, outcome: str):
    fake_api.body = body
    client.post("/imports/text", json={"text": "Pancakes"})
    (row,) = client.get("/imports/").json()
    assert row["source"] == "text"
    assert row["outcome"] == outcome
    assert row["recipe"] is None
    assert row["saved"] is False
    assert {k: row[k] for k in ("model", "input_tokens", "output_tokens")} == {
        "model": "claude-sonnet-5-6",
        "input_tokens": 2000,
        "output_tokens": 500,
    }
    assert row["cost_usd"] == pytest.approx(0.009)
    assert row["created_at"].endswith("Z") or row["created_at"].endswith("+00:00")


def test_failed_call_is_not_stored(client: TestClient, fake_api: FakeApi):
    fake_api.status = 500
    fake_api.body = {"type": "error", "error": {"type": "api_error", "message": "boom"}}
    assert client.post("/imports/text", json={"text": "Pancakes"}).status_code == 502
    assert client.get("/imports/").json() == []


def test_history_is_newest_first_with_source(client: TestClient, fake_api: FakeApi, recipe_site):
    client.post("/imports/text", json={"text": "Pancakes"})
    client.post("/imports/photos", json={"photos": [JPEG]})
    assert client.post("/imports/url", json={"url": "https://example.com/"}).status_code == 200
    assert [row["source"] for row in client.get("/imports/").json()] == ["url", "photos", "text"]


def test_saving_the_draft_links_its_cost_to_the_recipe(client: TestClient, fake_api: FakeApi):
    import_id = client.post("/imports/text", json={"text": "Pancakes"}).json()["import_id"]
    recipe = client.post("/recipes/", json={"name": "Pancakes", "import_id": import_id}).json()
    assert recipe["source_import"] == {
        "id": import_id,
        "original_parts": 1,
        "model": "claude-sonnet-5-6",
        "input_tokens": 2000,
        "output_tokens": 500,
        "cost_usd": pytest.approx(0.009),
    }
    assert client.get(f"/recipes/{recipe['id']}").json()["source_import"]["input_tokens"] == 2000
    (row,) = client.get("/imports/").json()
    assert row["recipe"] == {"id": recipe["id"], "name": "Pancakes"}


def test_recipe_without_an_import_has_no_cost(client: TestClient, recipe):
    assert client.get(f"/recipes/{recipe.id}").json()["source_import"] is None


def test_an_import_links_to_one_recipe(client: TestClient, fake_api: FakeApi, images_dir: Path):
    import_id = client.post("/imports/text", json={"text": "Pancakes"}).json()["import_id"]
    assert client.post("/recipes/", json={"name": "Pancakes", "import_id": import_id}).status_code == 201
    response = client.post("/recipes/", json={"name": "Waffles", "import_id": import_id, "image": upload()})
    assert response.status_code == 409
    assert response.json()["detail"] == "Unknown import, or a recipe was already saved from it"
    assert client.post("/recipes/", json={"name": "Crepes", "import_id": import_id + 1}).status_code == 409
    assert [r["name"] for r in client.get("/recipes/").json()] == ["Pancakes"]
    assert list(images_dir.glob("*")) == []  # refused before the image was written


def test_deleting_the_recipe_or_user_keeps_the_cost(client: TestClient, fake_api: FakeApi, user, db_session):
    import_id = client.post("/imports/text", json={"text": "Pancakes"}).json()["import_id"]
    recipe = client.post("/recipes/", json={"name": "Pancakes", "import_id": import_id}).json()
    assert client.delete(f"/recipes/{recipe['id']}").status_code == 204
    (row,) = client.get("/imports/").json()
    assert row["recipe"] is None
    assert row["saved"] is True
    # The deleted recipe's import can be saved again.
    assert client.post("/recipes/", json={"name": "Pancakes", "import_id": import_id}).status_code == 201

    other = db_session.get(RecipeImportRecord, import_id)
    other.user_id = user.id
    db_session.commit()
    assert client.delete(f"/users/{user.id}").status_code == 204
    db_session.expire_all()
    assert db_session.get(RecipeImportRecord, import_id).user_id is None
    assert len(client.get("/imports/").json()) == 1


def test_history_requires_login_not_admin(client: TestClient, db_session):
    client.cookies.clear()
    assert client.get("/imports/").status_code == 401


## Originals


def test_text_import_keeps_what_was_pasted(client: TestClient, fake_api: FakeApi):
    import_id = client.post("/imports/text", json={"text": "Pancakes ½ cup"}).json()["import_id"]
    detail = client.get(f"/imports/{import_id}").json()
    assert detail["text"] == "Pancakes ½ cup"
    assert (detail["source"], detail["original_parts"], detail["page_url"]) == ("text", 1, None)
    response = client.get(f"/imports/{import_id}/original/0")
    assert response.text == "Pancakes ½ cup"
    assert response.headers["content-type"] == "text/plain; charset=utf-8"


def test_photo_import_keeps_each_page_in_order(client: TestClient, fake_api: FakeApi):
    import_id = client.post("/imports/photos", json={"photos": [JPEG, JPEG_2]}).json()["import_id"]
    detail = client.get(f"/imports/{import_id}").json()
    assert (detail["original_parts"], detail["text"]) == (2, None)
    pages = [client.get(f"/imports/{import_id}/original/{part}") for part in range(2)]
    assert [page.content for page in pages] == [base64.b64decode(JPEG), base64.b64decode(JPEG_2)]
    assert pages[0].headers["content-type"] == "image/jpeg"
    assert client.get(f"/imports/{import_id}/original/2").status_code == 404


def test_url_import_keeps_the_page_as_text(client: TestClient, fake_api: FakeApi, recipe_site):
    import_id = client.post("/imports/url", json={"url": "https://example.com/"}).json()["import_id"]
    assert client.get(f"/imports/{import_id}").json()["page_url"] == "https://example.com/"
    response = client.get(f"/imports/{import_id}/original/0")
    assert response.text == RECIPE_PAGE  # the whole page, story and all, not what was sent to Claude
    # Served as text that browsers won't sniff, so the page's scripts never run on this origin.
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("body", [message("", "refusal"), message('{"name": "Pan', "max_tokens")])
def test_failed_parse_keeps_its_original(client: TestClient, fake_api: FakeApi, body: dict):
    fake_api.body = body
    client.post("/imports/text", json={"text": "Pancakes"})
    (row,) = client.get("/imports/").json()
    assert client.get(f"/imports/{row['id']}/original/0").text == "Pancakes"


def test_unsaved_row_leaves_no_original(client: TestClient, fake_api: FakeApi, imports_dir: Path, db_session, monkeypatch):
    def fail() -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(db_session, "commit", fail)
    with pytest.raises(RuntimeError):
        client.post("/imports/photos", json={"photos": [JPEG, JPEG_2]})
    assert list(imports_dir.glob("*")) == []


def test_api_error_keeps_nothing(client: TestClient, fake_api: FakeApi, imports_dir: Path):
    fake_api.status = 500
    fake_api.body = {"type": "error", "error": {"type": "api_error", "message": "boom"}}
    client.post("/imports/text", json={"text": "Pancakes"})
    assert not imports_dir.exists()


def test_import_from_before_originals(client: TestClient, db_session):
    row = RecipeImportRecord(source="text", model="m", input_tokens=1, output_tokens=1, outcome="draft")
    db_session.add(row)
    db_session.commit()
    detail = client.get(f"/imports/{row.id}").json()
    assert (detail["original_parts"], detail["text"]) == (0, None)
    assert client.get(f"/imports/{row.id}/original/0").status_code == 404


def test_missing_import_is_404(client: TestClient):
    assert client.get("/imports/1").status_code == 404
    assert client.get("/imports/1/original/0").status_code == 404


def test_originals_survive_deleting_the_recipe(client: TestClient, fake_api: FakeApi):
    import_id = client.post("/imports/text", json={"text": "Pancakes"}).json()["import_id"]
    recipe = client.post("/recipes/", json={"name": "Pancakes", "import_id": import_id}).json()
    client.delete(f"/recipes/{recipe['id']}")
    assert client.get(f"/imports/{import_id}").json()["text"] == "Pancakes"


@pytest.mark.parametrize("path", ["/imports/1", "/imports/1/original/0"])
def test_originals_require_login(client: TestClient, path: str):
    client.cookies.clear()
    assert client.get(path).status_code == 401


def test_text_original_is_read_as_utf8(client: TestClient, fake_api: FakeApi, monkeypatch: pytest.MonkeyPatch):
    """record() writes UTF-8, so the read must say so rather than use the locale's encoding.

    A non-UTF-8 locale can't be set up in a test (Python turns a C locale into UTF-8), so this checks the read asks for it.
    """
    import_id = client.post("/imports/text", json={"text": "Crème brûlée"}).json()["import_id"]
    encodings: list[str | None] = []
    read_text = Path.read_text

    def spy(self: Path, encoding: str | None = None, errors: str | None = None, newline: str | None = None) -> str:
        encodings.append(encoding)
        return read_text(self, encoding=encoding, errors=errors, newline=newline)

    monkeypatch.setattr(Path, "read_text", spy)
    assert client.get(f"/imports/{import_id}").json()["text"] == "Crème brûlée"
    assert encodings == ["utf-8"]


def test_missing_text_original_is_no_text(client: TestClient, fake_api: FakeApi, imports_dir: Path):
    import_id = client.post("/imports/text", json={"text": "Pancakes"}).json()["import_id"]
    for path in imports_dir.iterdir():
        path.unlink()
    response = client.get(f"/imports/{import_id}")
    assert response.status_code == 200
    assert (response.json()["original_parts"], response.json()["text"]) == (1, None)
    assert client.get(f"/imports/{import_id}/original/0").status_code == 404
