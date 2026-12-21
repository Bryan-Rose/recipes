from app.schemas.lookup import AliasedRead, LookupWrite


class AuthorCreate(LookupWrite):
    pass


class AuthorUpdate(LookupWrite):
    pass


class AuthorRead(AliasedRead):
    pass
