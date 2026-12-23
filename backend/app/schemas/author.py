from app.schemas.lookup import AliasedRead, AliasedUpdate, LookupWrite


class AuthorCreate(LookupWrite):
    pass


class AuthorUpdate(AliasedUpdate):
    pass


class AuthorRead(AliasedRead):
    pass


class AuthorWithUse(AuthorRead):
    """What the author routes return; cookbooks and recipes nest the plain AuthorRead."""

    recipe_count: int  # its cookbooks' recipes included
    cookbook_count: int
