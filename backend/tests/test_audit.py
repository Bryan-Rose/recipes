import json
from fractions import Fraction

import pytest

from app.services import audit
from app.services.audit import Content, Line, Source

# Every recipe here was written for these tests.

STORY = "I made this soup on the first cold night of the year. My neighbour asked for the recipe twice!"
INGREDIENTS = [
    "1¾ pounds Yukon Gold potatoes, peeled",
    "2 cloves garlic, minced",
    "1 cup (240 ml) milk",
    "1½ Tbsp olive oil",
    "8 ounces mozzarella",
    "1 teaspoon kosher salt",
    "Freshly ground black pepper",
    "2 teaspoons cumin seeds",
]
METHOD = [
    "1. Heat the oven to 400 degrees. Oil a large pan.",
    "2. Boil the potatoes until tender. Drain. Reserve 1 cup of the water.",
    "3. Mash everything together and bake for 45 minutes.",
]
SOUP = "\n".join(["Potato Bake", STORY, "Serves 4", *INGREDIENTS, *METHOD])


def line(amount: str, unit: str, *names: str, preparation: str = "", note: str = "") -> Line:
    return Line(sum((Fraction(part) for part in amount.split()), Fraction(0)), unit, names, preparation, note)


LINES = [
    line("7/4", "pound", "yukon gold potato", preparation="peeled"),
    line("2", "clove", "garlic", preparation="minced"),
    line("1", "cup", "milk"),
    line("3/2", "tablespoon", "olive oil"),
    line("8", "ounce", "mozzarella"),
    line("1", "teaspoon", "kosher salt"),
    line("1", "to taste", "black pepper"),
    line("2", "teaspoon", "cumin seed"),
]
STEPS = [
    "Heat the oven to 400 degrees. Oil a large pan.",
    "Boil the potatoes until tender. Drain. Reserve 1 cup of the water.",
    "Mash everything together and bake for 45 minutes.",
]


def content(lines=LINES, steps=STEPS, notes="", title="Potato Bake", groups=()) -> Content:
    return Content(list(lines), list(steps), notes, title, frozenset(groups))


def check(text: str, recipe: Content, draft: Content | None = None) -> list[tuple]:
    flags = audit.compare(Source(text.split("\n")), recipe, draft)
    assert flags is not None
    return [(flag.kind, flag.source, flag.recipe) for flag in flags]


def check_line(source: str, *lines: Line, notes: str = "") -> list[tuple]:
    """One source line beside a line and a step that match."""
    text = f"Dish\n1 cup rice\n{source}\nCook it all in a big pot."
    return check(text, content([line("1", "cup", "rice"), *lines], ["Cook it all in a big pot."], notes, "Dish"))


def test_a_recipe_that_matches_has_no_flags():
    assert check(SOUP, content()) == []


## Source lines


@pytest.mark.parametrize(
    ("text", "parts", "equivalents"),
    [
        ("½ cup water", [("1/2", "1/2", "cup")], []),
        ("1½ cups water", [("3/2", "3/2", "cup")], []),
        ("1 1/2 cups water", [("3/2", "3/2", "cup")], []),
        ("1 and 1/2 cups water", [("3/2", "3/2", "cup")], []),
        ("1\u20442 cup water", [("1/2", "1/2", "cup")], []),
        ("2.5 cups water", [("5/2", "5/2", "cup")], []),
        ("0.33 cup water", [("1/3", "1/3", "cup")], []),
        ("1.67 cups water", [("5/3", "5/3", "cup")], []),
        (".5 cup water", [("1/2", "1/2", "cup")], []),
        ("Two lemons", [("2", "2", None)], []),
        ("Juice of half a lemon", [("1/2", "1/2", None)], []),
        ("Half a dozen eggs", [("6", "6", None)], []),
        ("A dozen eggs", [("12", "12", None)], []),
        ("An onion", [("1", "1", None)], []),
        ("a cup of water", [("1", "1", "cup")], []),
        ("1-2 cups water", [("1", "2", "cup")], []),
        ("1 to 2 cups water", [("1", "2", "cup")], []),
        ("1½–2 cups water", [("3/2", "2", "cup")], []),
        ("¼ cup plus 3 tablespoons oil", [("1/4", "1/4", "cup"), ("3", "3", "tablespoon")], []),
        ("1 cup (240 ml) milk", [("1", "1", "cup")], [("240", "240", "milliliter")]),
        ("1 (28-ounce) can tomatoes", [("1", "1", None)], [("28", "28", "ounce")]),
        ("1 28-ounce can tomatoes", [("1", "1", None)], [("28", "28", "ounce")]),
        ("14½-ounce can tomatoes", [("1", "1", None)], [("29/2", "29/2", "ounce")]),
        ("5- to 6-ounce can tuna", [("1", "1", None)], [("5", "6", "ounce")]),
        ("250 g / 9 oz flour", [("250", "250", "gram")], [("9", "9", "ounce")]),
        ("1 T sugar", [("1", "1", "tablespoon")], []),
        ("1 t sugar", [("1", "1", "teaspoon")], []),
        ("2 tsp. sugar", [("2", "2", "teaspoon")], []),
        ("3 lbs beef", [("3", "3", "pound")], []),
        ("4 fl oz cream", [("4", "4", "fluid ounce")], []),
        ("500g flour", [("500", "500", "gram")], []),
        ("1 heaping cup flour", [("1", "1", "cup")], []),
        ("4 carrots, cut into 2-inch pieces", [("4", "4", None)], []),
        ("Kosher salt", [], []),
        ("1/0 cup water", [("1", "1", None)], []),  # no fraction, and no crash
    ],
)
def test_parses_amounts(text: str, parts: list, equivalents: list):
    parsed = audit.parse_line(text)
    assert [(str(q.low), str(q.high), q.unit) for q in parsed.parts] == parts
    assert [(str(q.low), str(q.high), q.unit) for q in parsed.equivalents] == equivalents


## Amounts and units


@pytest.mark.parametrize(
    ("source", "recipe"),
    [
        ("1½ Tbsp olive oil", line("3/2", "tablespoon", "olive oil")),
        ("1 cup (240 ml) milk", line("1", "cup", "milk")),
        ("2 large eggs", line("2", "whole", "egg", note="large")),
        ("3 garlic cloves, smashed", line("3", "clove", "garlic", preparation="smashed")),
        ("½ cinnamon stick", line("1/2", "whole", "cinnamon stick")),
        ("Juice of 1 lemon", line("1", "whole", "lemon", preparation="juiced")),
        ("1 pkg. yeast", line("1", "package", "yeast")),
        ("Pinch of nutmeg", line("1", "pinch", "nutmeg")),
        ("1 (14 1/2 oz) can diced tomatoes", line("1", "14.5-ounce can", "diced tomato")),
        ("1 14.5 ounce can diced tomatoes", line("1", "14.5-ounce can", "diced tomato")),
        ("2 (15-ounce) cans chickpeas", line("2", "15-ounce can", "chickpea")),
        ("14½-ounce can diced tomatoes", line("1", "14.5-ounce can", "diced tomato")),
        ("14½-ounce can diced tomatoes", line("1", "14.5 ounce can", "diced tomato")),
        ("5- to 6-ounce can tuna", line("1", "6-ounce can", "tuna", note="5- to 6-ounce")),
        ("14-ounce container tofu", line("14", "ounce", "tofu")),
        ("Two 15½-ounce cans chickpeas", line("2", "15.5-ounce can", "chickpea")),
        ("2 28-ounce cans tomatoes", line("2", "28-ounce can", "tomato")),
        ("1 (12- to 14-ounce) package tofu", line("1", "14-ounce package", "tofu", note="12- to 14-ounce")),
        ("1 (15-ounce) can chickpeas", line("1", "can", "chickpea", note="15-ounce can")),  # imported before sizes were kept
        ("1 package romaine hearts (6 to 8 ounces)", line("8", "ounce", "romaine heart", note="1 package, 6 to 8 ounces")),
        ("1 teaspoon salt", line("1", "teaspoon", "kosher salt")),
        ("Flaky sea salt, for serving", line("1", "to taste", "sea salt")),
    ],
)
def test_the_same_amount_written_another_way(source: str, recipe: Line):
    assert check_line(source, recipe) == []


@pytest.mark.parametrize(
    ("source", "recipe"),
    [
        ("1¾ pounds Yukon Gold potatoes", line("2", "pound", "potato")),
        ("1 t salt", line("1", "tablespoon", "salt")),
        ("1 T salt", line("1", "teaspoon", "salt")),
        ("3 garlic cloves", line("3", "whole", "garlic")),
        ("2 onions", line("2", "cup", "onion")),
        ("1 (14.5-ounce) can tomatoes", line("1", "28-ounce can", "tomato")),
        ("1 (14.5-ounce) can tomatoes", line("1", "14.5-gram can", "tomato")),
        ("1 (14.5-ounce) can tomatoes", line("1", "14.5-ounce jar", "tomato")),
        ("2 (15-ounce) cans chickpeas", line("1", "15-ounce can", "chickpea")),
        ("1 can tomatoes", line("1", "28-ounce can", "tomato")),
        ("14½-ounce can tomatoes", line("1", "28-ounce can", "tomato")),
        ("14½-ounce can tomatoes", line("2", "14.5-ounce can", "tomato")),
        # The old unit is an alias after a merge, which the check doesn't look at.
        ("8 ounces mozzarella", line("8", "cup", "mozzarella")),
        ("2 cloves garlic", line("2", "sprig", "garlic")),
    ],
)
def test_another_amount_or_unit_is_flagged(source: str, recipe: Line):
    assert check_line(source, recipe) == [("amount", source, str(recipe))]


def test_amounts_swapped_between_similar_names():
    text = "Dish\n1 tablespoon fish sauce\n2 teaspoons soy sauce\nCook it all in a big pot."
    lines = [line("2", "teaspoon", "fish sauce"), line("1", "tablespoon", "soy sauce")]
    flags = check(text, content(lines, ["Cook it all in a big pot."], title="Dish"))
    assert [flag[:2] for flag in flags] == [("amount", "1 tablespoon fish sauce"), ("amount", "2 teaspoons soy sauce")]


@pytest.mark.parametrize(
    ("source", "one", "two"),
    [
        (
            "3 garlic cloves: 1 grated, 2 sliced",
            line("1", "clove", "garlic", preparation="grated"),
            line("2", "clove", "garlic", preparation="sliced"),
        ),
        (
            "1/2 cup chopped basil, plus 1 tablespoon torn basil",
            line("1/2", "cup", "basil", preparation="chopped"),
            line("1", "tablespoon", "basil", preparation="torn"),
        ),
        ("3 tablespoons capers, plus 4 teaspoons caper brine", line("3", "tablespoon", "caper"), line("4", "teaspoon", "caper brine")),
        ("2 large eggs\n3 large egg yolks", line("2", "whole", "egg", note="large"), line("3", "whole", "egg", note="large, yolks")),
        (
            "2 teaspoons soy sauce\n1 teaspoon fish sauce (or more soy sauce)",
            line("2", "teaspoon", "soy sauce"),
            line("1", "teaspoon", "fish sauce", note="or more soy sauce"),
        ),
    ],
)
def test_amounts_swapped_between_lines_that_look_alike(source: str, one: Line, two: Line):
    text = f"Dish\n{source}\nCook it all in a big pot."
    swapped = [one._replace(amount=two.amount, unit=two.unit), two._replace(amount=one.amount, unit=one.unit)]
    assert check(text, content([one, two], ["Cook it all in a big pot."], title="Dish")) == []
    flags = check(text, content(swapped, ["Cook it all in a big pot."], title="Dish"))
    assert [flag[:2] for flag in flags] == [("amount", row) for row in source.split("\n")]


def test_a_word_said_of_both_amounts_tells_no_swap():
    melted = line("1/4", "cup", "butter", preparation="melted")
    assert check_line("1/4 cup plus 2 tablespoons butter, melted", melted, line("2", "tablespoon", "butter")) == []
    # Nor do two lines for the same ingredient that say nothing more.
    text = "Dish\n1 teaspoon salt\n2 teaspoons salt\nCook it all in a big pot."
    lines = [line("2", "teaspoon", "salt"), line("1", "teaspoon", "salt")]
    assert check(text, content(lines, ["Cook it all in a big pot."], title="Dish")) == []


def test_a_flag_shows_the_source_line_and_the_amount():
    assert check_line("1¾ pounds potatoes", line("2 1/2", "pound", "potato")) == [("amount", "1¾ pounds potatoes", "2 1/2 pound potato")]


def test_added_amounts_need_a_line_each():
    source = "¼ cup plus 3 tablespoons olive oil"
    cup, spoons = line("1/4", "cup", "olive oil"), line("3", "tablespoon", "olive oil")
    assert check_line(source, cup, spoons) == []
    for lines in ((line("19/4", "cup", "olive oil"),), (cup,), (spoons,), (cup, line("2", "tablespoon", "olive oil")), (cup, cup)):
        assert ("amount", source) in [flag[:2] for flag in check_line(source, *lines)]


def test_an_amount_divided_in_its_line_is_one_line_or_one_for_each_share():
    source = "3 garlic cloves: 1 grated, 2 sliced"
    one, two = line("1", "clove", "garlic", preparation="grated"), line("2", "clove", "garlic", preparation="sliced")
    assert check_line(source, one, two) == []
    assert check_line(source, line("3", "clove", "garlic")) == []
    for lines in ((one,), (two,), (one, one), (line("2", "clove", "garlic"), two), (one, two, two)):
        assert check_line(source, *lines) != []


def test_a_range_is_its_larger_amount_with_the_range_noted():
    source = "1 to 2 cups stock"
    assert check_line(source, line("2", "cup", "stock", note="1-2 cups")) == []
    assert check_line(source, line("2", "cup", "stock")) == [("range", source, "2 cup stock")]
    assert check_line(source, line("1", "cup", "stock", note="1-2 cups")) == [("amount", source, "1 cup stock")]


def test_a_rounded_amount_needs_its_original_in_the_notes():
    source, cream = "1/5 cup cream", line("1/4", "cup", "cream")
    assert check_line(source, cream) == [("rounded", source, "1/4 cup cream")]
    assert check_line(source, cream, notes="The recipe uses 1/5 cup cream.") == []
    assert check_line(source, line("1/2", "cup", "cream"), notes="1/5 cup cream") == [("amount", source, "1/2 cup cream")]
    # Smaller than any amount that can be stored.
    assert check_line("1/20 teaspoon saffron", line("1/8", "teaspoon", "saffron")) == [
        ("rounded", "1/20 teaspoon saffron", "1/8 teaspoon saffron")
    ]


@pytest.mark.parametrize("source", ["a generous glug of oil", "A few basil leaves"])
def test_an_amount_no_number_stands_for(source: str):
    name = "oil" if "oil" in source else "basil"
    assert check_line(source, line("1", "to taste", name)) == [("unchecked_line", source, f"1 to taste {name}")]


## Missing and extra lines


@pytest.mark.parametrize("position", [0, 4, 8])
def test_a_dropped_line_without_an_amount(position: int):
    """Wherever it is among the ingredients, even above the first amount and below a story."""
    pepper = "Freshly ground black pepper"
    others = [text for text in INGREDIENTS if text != pepper]
    text = "\n".join(["Potato Bake", STORY, *others[:position], pepper, *others[position:], *METHOD])
    assert check(text, content()) == []
    assert check(text, content([*LINES[:6], LINES[7]])) == [("unchecked_line", pepper, None)]


def test_a_dropped_line_with_an_amount():
    assert check(SOUP, content(LINES[:-1])) == [("missing_line", "2 teaspoons cumin seeds", None)]


def test_an_added_line():
    assert check(SOUP, content([*LINES, line("1", "cup", "sugar")])) == [("extra_line", None, "1 cup sugar")]


def test_one_of_two_ingredients_in_a_line():
    source = "Kosher salt and ground black pepper"
    salt, pepper = line("1", "to taste", "kosher salt"), line("1", "to taste", "black pepper")
    assert check_line(source, salt, pepper) == []
    assert check_line(source, salt) == [("unchecked_line", source, "1 to taste kosher salt")]


def test_headings_order_and_several_blocks():
    text = (
        "Dumplings\nFor the dough:\n2 cups flour\n1 cup water\nKnead the dough well and let it rest.\n"
        "SAUCE\n3 tablespoons soy sauce\n1 teaspoon sugar\nStir the sauce until it is smooth.\nMakes 24 dumplings"
    )
    lines = [
        line("1", "teaspoon", "sugar"),
        line("3", "tablespoon", "soy sauce"),
        line("1", "cup", "water"),
        line("2", "cup", "flour"),
    ]
    steps = ["Knead the dough well and let it rest.", "Stir the sauce until it is smooth."]
    assert check(text, content(lines, steps, title="Dumplings")) == []
    assert check(text, content(lines[1:], steps, title="Dumplings")) == [("missing_line", "1 teaspoon sugar", None)]


@pytest.mark.parametrize(
    ("heading", "title"),
    [("Potato Bake", "Potato Bake"), ("Topping", "Potato Bake"), ("Serves 4", "Potato Bake"), ("Serve 4 to 6", "Potato Bake")],
)
def test_what_stands_directly_above_the_ingredients_is_no_ingredient(heading: str, title: str):
    text = "\n".join(["A page from the family book", heading, *INGREDIENTS, *METHOD])
    assert check(text, content(title=title, groups=["Topping"])) == []


## Names


@pytest.mark.parametrize(
    ("names", "draft_name", "expected"),
    [
        (("green onion", "scallion"), None, []),  # merged: the old name is an alias
        (("green onion",), "scallion", []),  # renamed: the draft had the source's name
        (("green onion",), "green onion", [("unchecked_line", "2 scallions", "2 whole green onion")]),
        (("green onion",), None, [("unchecked_line", "2 scallions", "2 whole green onion")]),
    ],
)
def test_names(names: tuple[str, ...], draft_name: str | None, expected: list):
    text = "Rice\n1 cup rice\n2 scallions\nCook the rice with the greens."
    steps = ["Cook the rice with the greens."]
    rice = line("1", "cup", "rice")
    draft = content([rice, line("2", "whole", draft_name)], steps, title="Rice") if draft_name else None
    assert check(text, content([rice, line("2", "whole", *names)], steps, title="Rice"), draft) == expected


def test_a_name_claude_got_wrong():
    cream = line("1", "cup", "cream")
    text = "Dish\n1 cup buttermilk\n2 eggs\nWhisk them until they are smooth."
    recipe = content([cream, line("2", "whole", "egg")], ["Whisk them until they are smooth."], title="Dish")
    assert check(text, recipe, recipe) == [("unchecked_line", "1 cup buttermilk", "1 cup cream")]


## Steps


def edited(old: str, new: str) -> Content:
    steps = [step.replace(old, new).strip() for step in STEPS]
    assert steps != STEPS
    return content(steps=[step for step in steps if step])


@pytest.mark.parametrize(
    ("old", "new", "flag"),
    [
        ("Reserve 1 cup of the water.", "", ("missing_step", "Reserve 1 cup of the water.", None)),
        ("Heat the oven to 400 degrees.", "", ("missing_step", "Heat the oven to 400 degrees.", None)),
        ("Drain.", "", ("missing_step", "Drain.", None)),
        (
            "45",
            "25",
            (
                "changed_step",
                "Mash everything together and bake for 45 minutes.",
                "Mash everything together and bake for 25 minutes.",
            ),
        ),
        ("Drain.", "Drain. Chill it overnight.", ("extra_step", None, "Chill it overnight.")),
    ],
)
def test_changed_steps(old: str, new: str, flag: tuple):
    assert check(SOUP, edited(old, new)) == [flag]


def test_only_the_form_of_a_step_differs():
    text = "Dish\n1 cup rice\n3.  Add ½ cup water .\nCook the rice. Let it stand."
    recipe = content([line("1", "cup", "rice")], ["Add 1/2 cup water", "COOK the rice", "Let it stand"], title="Dish")
    assert check(text, recipe) == []


def test_a_repeated_sentence_dropped_once():
    text = "Dish\n1 cup rice\nSeason with salt and pepper. Cook the rice.\nSeason with salt and pepper."
    rice = [line("1", "cup", "rice")]
    assert check(text, content(rice, ["Season with salt and pepper. Cook the rice.", "Season with salt and pepper."], title="Dish")) == []
    assert check(text, content(rice, ["Season with salt and pepper. Cook the rice."], title="Dish")) == [
        ("missing_step", "Season with salt and pepper.", None)
    ]


def test_story_and_tips():
    tip = "The bake keeps for three days in the fridge."
    text = f"{SOUP}\nMake It Ahead\n{tip}"
    assert check(text, content(notes=f"Serves 4. {tip}")) == []
    assert check(text, content()) == [("missing_step", tip, None)]


def test_a_note_that_only_resembles_a_step_does_not_cover_it():
    text = "Dish\n1 cup rice\nCook the rice slowly.\nCool and serve at room temperature."
    recipe = content([line("1", "cup", "rice")], ["Cook the rice slowly."], "Serve at room temperature with drinks.", "Dish")
    assert check(text, recipe) == [("missing_step", "Cool and serve at room temperature.", None)]


@pytest.mark.parametrize("step", ["Freshly ground black pepper.", "3. Serve warm", "15 minutes before serving, stir the sauce"])
def test_steps_that_look_like_ingredients(step: str):
    text = f"Sauce\n1 cup cream\n2 tablespoons butter\n{step}\nMelt the butter into the cream."
    recipe = content([line("1", "cup", "cream"), line("2", "tablespoon", "butter")], ["Melt the butter into the cream."], title="Sauce")
    assert check(text, recipe) == [("missing_step", audit._STEP_NUMBER.sub("", step), None)]


def test_a_source_without_a_method():
    text = "Dish\n1 cup rice\n2 eggs"
    recipe = content([line("1", "cup", "rice"), line("2", "whole", "egg")], ["Cook the rice."], title="Dish")
    assert check(text, recipe) == [("unchecked_method", None, None)]


## Web pages

PAGE = {
    "@type": "Recipe",
    "name": "Rice",
    "recipeIngredient": ["1 cup rice", "2 eggs", "Topping:", "Salt &amp; pepper"],
    "recipeInstructions": [
        {"@type": "HowToSection", "itemListElement": [{"@type": "HowToStep", "text": "Cook the rice."}]},
        {"@type": "HowToStep", "text": "Fry the eggs in a hot pan."},
        "Serve them together.",
    ],
}
RICE = content(
    [line("1", "cup", "rice"), line("2", "whole", "egg"), line("1", "to taste", "salt"), line("1", "to taste", "pepper")],
    ["Cook the rice.", "Fry the eggs in a hot pan.", "Serve them together."],
    title="Rice",
)


def test_a_pages_recipe_data():
    source = audit.read_page(json.dumps(PAGE))
    assert audit.compare(source, RICE) == []
    (flag,) = audit.compare(source, RICE._replace(steps=RICE.steps[1:])) or []
    assert (flag.kind, flag.source) == ("missing_step", "Cook the rice.")


@pytest.mark.parametrize(
    "instructions",
    [
        "Cook the rice.\nFry the eggs in a hot pan.\nServe them together.",
        "<p>Cook the rice.</p><p>Fry the eggs in a hot pan.</p>Serve them together.",
    ],
)
def test_a_pages_instructions_as_one_text(instructions: str):
    assert audit.compare(audit.read_page(json.dumps({**PAGE, "recipeInstructions": instructions})), RICE) == []


@pytest.mark.parametrize(
    "extra", [{"recipeIngredient": None}, {"recipeIngredient": "Rice:"}, {"recipeIngredient": [3], "recipeInstructions": 4}]
)
def test_a_pages_recipe_data_without_ingredients(extra: dict):
    assert audit.compare(audit.read_page(json.dumps({**PAGE, **extra})), RICE) is None


def test_a_page_as_text_with_comments():
    page = "Menu\nRice\n1 cup rice\n2 eggs\nCook the rice.\nFry the eggs in a hot pan.\nServe them together.\nAnn: I loved this so much!\nShare it"
    recipe = RICE._replace(lines=RICE.lines[:2])
    flags = audit.compare(audit.read_page(page), recipe) or []
    assert [(flag.kind, flag.source) for flag in flags] == [("unchecked_method", None)]
    flags = audit.compare(audit.read_page(page), recipe._replace(steps=[recipe.steps[0], recipe.steps[2]])) or []
    assert [(flag.kind, flag.source) for flag in flags] == [("missing_step", "Fry the eggs in a hot pan."), ("unchecked_method", None)]


def test_a_text_without_ingredient_lines():
    assert audit.compare(Source(["Rice", "Cook some rice and enjoy it with friends."]), RICE) is None


## When a flag arose


def test_when_a_flag_arose():
    def origins(recipe: Content, draft: Content | None) -> list[str]:
        return [flag.origin for flag in audit.compare(Source(SOUP.split("\n")), recipe, draft) or []]

    two = content([line("2", "pound", "potato"), *LINES[1:]])
    three = content([line("3", "pound", "potato"), *LINES[1:]])
    assert origins(two, two) == ["draft"]
    assert origins(two, content()) == ["later"]
    assert origins(three, two) == ["later"]
    assert origins(two, None) == ["unknown"]


## One mistake at a time


def swap(index: int, **changes) -> Content:
    return content([*LINES[:index], LINES[index]._replace(**changes), *LINES[index + 1 :]])


MISTAKES = {
    "amount": swap(0, amount=Fraction(2)),
    "unit": swap(5, unit="tablespoon"),
    "merged standard unit": swap(4, unit="cup"),
    "merged piece unit": swap(1, unit="sprig"),
    "dropped line": content(LINES[1:]),
    "dropped line without an amount": content([*LINES[:6], LINES[7]]),
    "added line": content([*LINES, line("2", "teaspoon", "sugar")]),
    "first sentence": edited("Heat the oven to 400 degrees.", ""),
    "last sentence": edited("Mash everything together and bake for 45 minutes.", ""),
    "number in a step": edited("400", "350"),
}


@pytest.mark.parametrize("mistake", MISTAKES)
def test_every_mistake_is_flagged(mistake: str):
    assert len(check(SOUP, MISTAKES[mistake])) == 1


def test_the_first_books_known_mistakes():
    """Both came out of the first trial import (#232, #251), in other words here: 1 3/4 read as 2, and "plus" added up."""
    assert check_line("1¾ pounds potatoes, peeled", line("2", "pound", "potato"))
    assert check_line("¼ cup plus 3 tablespoons oil, divided", line("19/4", "cup", "oil", note="divided"))
