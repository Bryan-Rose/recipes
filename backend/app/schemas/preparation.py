from app.schemas.lookup import AliasedRead, AliasedUpdate, DedupedUse, LookupWrite


class PreparationCreate(LookupWrite):
    pass


class PreparationUpdate(AliasedUpdate):
    pass


class PreparationRead(AliasedRead):
    pass


class PreparationWithUse(PreparationRead, DedupedUse):
    pass
