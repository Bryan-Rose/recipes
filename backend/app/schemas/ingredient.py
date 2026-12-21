from app.schemas.lookup import AliasedRead, LookupWrite


class IngredientCreate(LookupWrite):
    pass


class IngredientUpdate(LookupWrite):
    pass


class IngredientRead(AliasedRead):
    pass
