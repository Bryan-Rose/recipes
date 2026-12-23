from app.schemas.lookup import LookupRead, LookupWrite


class TagCreate(LookupWrite):
    pass


class TagUpdate(LookupWrite):
    pass


class TagRead(LookupRead):
    pass


class TagWithUse(TagRead):
    recipe_count: int
