from app.schemas.lookup import AliasedRead, LookupWrite


class MeasurementCreate(LookupWrite):
    pass


class MeasurementUpdate(LookupWrite):
    pass


class MeasurementRead(AliasedRead):
    pass
