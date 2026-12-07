from fastapi.testclient import TestClient

from app.schemas.ingredient import IngredientRead
from app.schemas.measurement import MeasurementRead


def _recipe(client: TestClient, name: str, servings: int | None, ingredients: list[tuple[int, int, int, int]]) -> int:
    """ingredients: (ingredient_id, measurement_id, numerator, denominator)."""
    body = {
        "name": name,
        "servings": servings,
        "recipe_ingredients": [
            {"ingredient_id": i, "measurement_id": m, "amount_numerator": n, "amount_denominator": d} for i, m, n, d in ingredients
        ],
    }
    response = client.post("/recipes/", json=body)
    assert response.status_code == 201
    return response.json()["id"]


def _lines(client: TestClient) -> list[tuple[str, str, int, int, bool]]:
    response = client.get("/shopping-list")
    assert response.status_code == 200
    return [
        (line["ingredient"]["name"], line["measurement"]["name"], line["amount_numerator"], line["amount_denominator"], line["checked"])
        for line in response.json()["lines"]
    ]


def test_empty_list(client: TestClient):
    assert client.get("/shopping-list").json() == {"recipes": [], "lines": []}


def test_sums_by_ingredient_and_measurement(client: TestClient, ingredient: IngredientRead, measurement: MeasurementRead):
    gram = client.post("/measurements/", json={"name": "gram"}).json()["id"]
    flour = client.post("/ingredients/", json={"name": "flour"}).json()["id"]
    a = _recipe(client, "Cake", None, [(ingredient.id, measurement.id, 1, 3), (flour, measurement.id, 2, 1)])
    b = _recipe(client, "Biscuits", None, [(ingredient.id, measurement.id, 1, 8), (ingredient.id, gram, 50, 1)])
    for recipe_id in (a, b):
        assert client.put(f"/shopping-list/recipes/{recipe_id}", json={}).status_code == 200

    # ⅓ + ⅛ cup stays exact as 11/24; grams stay a separate line. Sorted by ingredient, then measurement.
    assert _lines(client) == [
        ("butter", "cup", 11, 24, False),
        ("butter", "gram", 50, 1, False),
        ("flour", "cup", 2, 1, False),
    ]
    assert [r["name"] for r in client.get("/shopping-list").json()["recipes"]] == ["Biscuits", "Cake"]


def test_scales_by_servings_exactly(client: TestClient, ingredient: IngredientRead, measurement: MeasurementRead):
    recipe_id = _recipe(client, "Cake", 4, [(ingredient.id, measurement.id, 1, 3)])
    response = client.put(f"/shopping-list/recipes/{recipe_id}", json={"servings": 6})
    assert response.json()["recipes"] == [{"recipe_id": recipe_id, "name": "Cake", "servings": 6, "recipe_servings": 4, "batches": 1}]
    assert _lines(client) == [("butter", "cup", 1, 2, False)]  # ⅓ × 6/4

    # PUT again changes the servings rather than adding the recipe twice.
    client.put(f"/shopping-list/recipes/{recipe_id}", json={"servings": None})
    assert _lines(client) == [("butter", "cup", 1, 3, False)]
    assert len(client.get("/shopping-list").json()["recipes"]) == 1


def test_checks_and_adding_a_recipe_unchecks_its_lines(client: TestClient, ingredient: IngredientRead, measurement: MeasurementRead):
    salt = client.post("/ingredients/", json={"name": "salt"}).json()["id"]
    a = _recipe(client, "Cake", None, [(ingredient.id, measurement.id, 1, 1), (salt, measurement.id, 1, 1)])
    b = _recipe(client, "Toast", None, [(ingredient.id, measurement.id, 1, 1)])
    client.put(f"/shopping-list/recipes/{a}", json={})
    for i in (ingredient.id, salt):
        assert client.put(f"/shopping-list/checks/{i}/{measurement.id}").status_code == 204
    assert client.put(f"/shopping-list/checks/{salt}/{measurement.id}").status_code == 204  # idempotent
    assert [line[4] for line in _lines(client)] == [True, True]

    # Toast needs more butter, so butter is to buy again; salt stays ticked.
    client.put(f"/shopping-list/recipes/{b}", json={})
    assert [(line[0], line[4]) for line in _lines(client)] == [("butter", False), ("salt", True)]

    assert client.delete(f"/shopping-list/checks/{salt}/{measurement.id}").status_code == 204
    assert client.delete(f"/shopping-list/checks/{salt}/{measurement.id}").status_code == 204
    assert [line[4] for line in _lines(client)] == [False, False]


def test_remove_and_clear(client: TestClient, ingredient: IngredientRead, measurement: MeasurementRead):
    a = _recipe(client, "Cake", None, [(ingredient.id, measurement.id, 1, 1)])
    b = _recipe(client, "Toast", None, [])
    client.put(f"/shopping-list/recipes/{a}", json={})
    client.put(f"/shopping-list/recipes/{b}", json={})
    client.put(f"/shopping-list/checks/{ingredient.id}/{measurement.id}")

    assert client.delete(f"/shopping-list/recipes/{b}").status_code == 204
    assert client.delete(f"/shopping-list/recipes/{b}").status_code == 404
    assert [r["recipe_id"] for r in client.get("/shopping-list").json()["recipes"]] == [a]

    assert client.delete("/shopping-list").status_code == 204
    assert client.get("/shopping-list").json() == {"recipes": [], "lines": []}
    # The tick went with it: a line that appears later, by editing a listed recipe, starts unticked.
    client.put(f"/shopping-list/recipes/{b}", json={})
    body = {"ingredient_id": ingredient.id, "measurement_id": measurement.id, "amount_numerator": 1}
    assert client.post(f"/recipes/{b}/recipeingredients/", json=body).status_code == 201
    assert _lines(client) == [("butter", "cup", 1, 1, False)]


def test_unknown_recipe_or_line(client: TestClient, ingredient: IngredientRead, measurement: MeasurementRead):
    assert client.put("/shopping-list/recipes/999", json={}).status_code == 404
    # A line that isn't on the list can't be ticked, so no tick waits for one to appear.
    assert client.put(f"/shopping-list/checks/{ingredient.id}/{measurement.id}").status_code == 404
    assert client.put(f"/shopping-list/checks/{ingredient.id}/999").status_code == 404


def test_invalid_servings(client: TestClient, recipe):
    for servings in (0, True, 2**53):
        assert client.put(f"/shopping-list/recipes/{recipe.id}", json={"servings": servings}).status_code == 422


def test_deleting_a_recipe_or_lookup_is_not_blocked(client: TestClient, measurement: MeasurementRead):
    salt = client.post("/ingredients/", json={"name": "salt"}).json()["id"]
    recipe_id = _recipe(client, "Cake", None, [(salt, measurement.id, 1, 1)])
    client.put(f"/shopping-list/recipes/{recipe_id}", json={})
    assert client.put(f"/shopping-list/checks/{salt}/{measurement.id}").status_code == 204

    assert client.delete(f"/recipes/{recipe_id}").status_code == 204
    assert client.delete(f"/ingredients/{salt}").status_code == 204
    assert client.get("/shopping-list").json() == {"recipes": [], "lines": []}


def test_requires_login(client: TestClient):
    client.cookies.clear()
    assert client.get("/shopping-list").status_code == 401


def test_a_tick_covers_the_amount_it_was_ticked_at(
    client: TestClient, db_session, ingredient: IngredientRead, measurement: MeasurementRead
):
    cake = _recipe(client, "Cake", 4, [(ingredient.id, measurement.id, 1, 1)])
    toast = _recipe(client, "Toast", None, [])
    client.put(f"/shopping-list/recipes/{cake}", json={"servings": 4})
    client.put(f"/shopping-list/recipes/{toast}", json={})
    assert client.put(f"/shopping-list/checks/{ingredient.id}/{measurement.id}").status_code == 204

    def butter_ticked() -> bool:
        return _lines(client)[0][4]

    # Needing less keeps it ticked: fewer servings.
    client.put(f"/shopping-list/recipes/{cake}", json={"servings": 2})
    assert butter_ticked()
    # Back up to the amount it was ticked at: still covered.
    client.put(f"/shopping-list/recipes/{cake}", json={"servings": 4})
    assert butter_ticked()

    # Editing a listed recipe to need more puts it back to buy.
    body = {"ingredient_id": ingredient.id, "measurement_id": measurement.id, "amount_numerator": 1, "amount_denominator": 2}
    assert client.post(f"/recipes/{toast}/recipeingredients/", json=body).status_code == 201
    assert not butter_ticked()

    # Re-ticking covers the new amount; removing a recipe needs less, so it stays ticked.
    client.put(f"/shopping-list/checks/{ingredient.id}/{measurement.id}")
    assert butter_ticked()
    client.delete(f"/shopping-list/recipes/{toast}")
    assert butter_ticked()


def test_a_tick_goes_when_its_line_leaves_the_list(client: TestClient, ingredient: IngredientRead, measurement: MeasurementRead):
    """However the line leaves, a line that comes back starts unticked, with no list read in between."""
    butter = {"ingredient_id": ingredient.id, "measurement_id": measurement.id, "amount_numerator": 1}
    cake = _recipe(client, "Cake", None, [(ingredient.id, measurement.id, 1, 1)])
    toast = _recipe(client, "Toast", None, [(ingredient.id, measurement.id, 1, 2)])

    def tick_then(leave) -> bool:
        """Lists Cake, ticks butter, runs `leave`, lists Toast; is butter still ticked?"""
        client.put(f"/shopping-list/recipes/{cake}", json={})
        assert client.put(f"/shopping-list/checks/{ingredient.id}/{measurement.id}").status_code == 204
        leave()
        lines = client.put(f"/shopping-list/recipes/{toast}", json={}).json()["lines"]
        client.delete("/shopping-list")
        return lines[0]["checked"]

    assert not tick_then(lambda: client.delete(f"/shopping-list/recipes/{cake}"))

    def drop_butter_from_cake():
        ri = client.get(f"/recipes/{cake}").json()["recipe_ingredients"][0]["id"]
        assert client.delete(f"/recipes/{cake}/recipeingredients/{ri}").status_code == 204

    assert not tick_then(drop_butter_from_cake)
    client.post(f"/recipes/{cake}/recipeingredients/", json=butter)

    def move_cake_to_grams():
        gram = client.post("/measurements/", json={"name": "gram"}).json()["id"]
        ri = client.get(f"/recipes/{cake}").json()["recipe_ingredients"][0]["id"]
        assert client.patch(f"/recipes/{cake}/recipeingredients/{ri}", json={"measurement_id": gram}).status_code == 200

    assert not tick_then(move_cake_to_grams)
    ri = client.get(f"/recipes/{cake}").json()["recipe_ingredients"][0]["id"]
    client.patch(f"/recipes/{cake}/recipeingredients/{ri}", json={"measurement_id": measurement.id})

    assert not tick_then(lambda: client.delete(f"/recipes/{cake}"))


def test_a_tick_stays_while_its_line_does(client: TestClient, ingredient: IngredientRead, measurement: MeasurementRead):
    cake = _recipe(client, "Cake", None, [(ingredient.id, measurement.id, 1, 1)])
    client.put(f"/shopping-list/recipes/{cake}", json={})
    client.put(f"/shopping-list/checks/{ingredient.id}/{measurement.id}")
    # An unrelated commit doesn't touch it.
    client.post("/tags/", json={"name": "quick"})
    assert _lines(client)[0][4]


def test_ticks_amounts_beyond_64_bits(client: TestClient, ingredient: IngredientRead, measurement: MeasurementRead):
    # Coprime servings near 2**53: shopped at 1 each, butter sums to a fraction whose denominator is ~8e31.
    for name, servings in (("A", 9007199254740881), ("B", 9007199254740857)):
        recipe_id = _recipe(client, name, servings, [(ingredient.id, measurement.id, 1, 1)])
        client.put(f"/shopping-list/recipes/{recipe_id}", json={"servings": 1})
    assert client.put(f"/shopping-list/checks/{ingredient.id}/{measurement.id}").status_code == 204
    assert _lines(client)[0][4]


def test_prune_sees_the_commits_own_changes_without_autoflush(
    client: TestClient, db_session, ingredient: IngredientRead, measurement: MeasurementRead
):
    from sqlalchemy.orm import sessionmaker

    from app.models.shopping import ShoppingListCheck, ShoppingListRecipe

    recipe_id = _recipe(client, "Cake", None, [(ingredient.id, measurement.id, 1, 1)])
    client.put(f"/shopping-list/recipes/{recipe_id}", json={})
    client.put(f"/shopping-list/checks/{ingredient.id}/{measurement.id}")

    # Like the app's SessionLocal: the pending delete must be flushed before the prune runs.
    session = sessionmaker(bind=db_session.get_bind(), autoflush=False)()
    session.delete(session.get_one(ShoppingListRecipe, recipe_id))
    session.commit()
    assert session.query(ShoppingListCheck).count() == 0
    session.close()


def test_batches_scale_a_recipe_without_servings(client: TestClient, ingredient: IngredientRead, measurement: MeasurementRead):
    toast = _recipe(client, "Toast", None, [(ingredient.id, measurement.id, 1, 4)])
    cake = _recipe(client, "Cake", 4, [(ingredient.id, measurement.id, 1, 1)])
    response = client.put(f"/shopping-list/recipes/{toast}", json={"batches": 3})
    assert response.json()["recipes"] == [{"recipe_id": toast, "name": "Toast", "servings": None, "recipe_servings": None, "batches": 3}]
    assert _lines(client) == [("butter", "cup", 3, 4, False)]

    # A recipe with a servings count scales by those; batches don't apply to it.
    client.put(f"/shopping-list/recipes/{cake}", json={"servings": 4, "batches": 2})
    assert _lines(client) == [("butter", "cup", 7, 4, False)]

    assert client.put(f"/shopping-list/recipes/{toast}", json={"batches": 0}).status_code == 422


def test_a_listed_recipe_keeps_its_amounts_when_it_loses_or_gains_servings(
    client: TestClient, ingredient: IngredientRead, measurement: MeasurementRead
):
    bread = _recipe(client, "Bread", 4, [(ingredient.id, measurement.id, 1, 1)])
    client.put(f"/shopping-list/recipes/{bread}", json={"servings": 6})
    assert _lines(client) == [("butter", "cup", 3, 2, False)]

    # 6 servings of a recipe for 4 becomes 2 batches: rounded up, so never short.
    assert client.patch(f"/recipes/{bread}", json={"servings": None}).status_code == 200
    listed = client.get("/shopping-list").json()["recipes"][0]
    assert (listed["servings"], listed["batches"]) == (None, 2)
    assert _lines(client) == [("butter", "cup", 2, 1, False)]

    # 2 batches of a recipe now for 3 becomes 6 servings.
    assert client.patch(f"/recipes/{bread}", json={"servings": 3}).status_code == 200
    assert _lines(client) == [("butter", "cup", 2, 1, False)]
    assert client.get("/shopping-list").json()["recipes"][0]["servings"] == 6

    # One servings count for another keeps the list's 6 servings, the people to feed, so the amounts follow
    # the recipe's new yield: the same cup now serves 2.
    assert client.patch(f"/recipes/{bread}", json={"servings": 2}).status_code == 200
    assert _lines(client) == [("butter", "cup", 3, 1, False)]


def test_a_listed_recipe_as_written_stays_as_written(client: TestClient, ingredient: IngredientRead, measurement: MeasurementRead):
    bread = _recipe(client, "Bread", 4, [(ingredient.id, measurement.id, 1, 1)])
    client.put(f"/shopping-list/recipes/{bread}", json={})
    client.patch(f"/recipes/{bread}", json={"servings": None})
    assert _lines(client) == [("butter", "cup", 1, 1, False)]
    client.patch(f"/recipes/{bread}", json={"servings": 8})
    assert _lines(client) == [("butter", "cup", 1, 1, False)]
