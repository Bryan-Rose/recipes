from app.schemas.lookup import AliasedRead, AliasedUpdate, DedupedUse, LookupWrite


class IngredientCreate(LookupWrite):
    pass


class IngredientUpdate(AliasedUpdate):
    pass


class IngredientRead(AliasedRead):
    pass


class IngredientWithUse(IngredientRead, DedupedUse):
    pass
