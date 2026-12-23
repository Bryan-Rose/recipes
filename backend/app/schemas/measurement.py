from app.schemas.lookup import AliasedRead, AliasedUpdate, DedupedUse, LookupWrite


class MeasurementCreate(LookupWrite):
    pass


class MeasurementUpdate(AliasedUpdate):
    pass


class MeasurementRead(AliasedRead):
    pass


class MeasurementWithUse(MeasurementRead, DedupedUse):
    pass
