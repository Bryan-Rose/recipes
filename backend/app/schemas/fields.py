"""Field types for values that cross the API boundary into or out of SQLite."""

import base64
from datetime import UTC, date, datetime
from typing import Annotated, Literal, TypeVar

from fastapi import Path
from pydantic import AfterValidator, BeforeValidator, Field, SecretStr, StringConstraints
from pydantic.json_schema import SkipJsonSchema

# Integers beyond SQLite's signed 64-bit range make the driver raise
# OverflowError (a 500). The bound is tighter still: 2**53 - 1 is the largest
# integer JavaScript (the frontend) and JSON-as-float can represent exactly.
_MAX_INT = 2**53 - 1


def _not_bool(value: object) -> object:
    # Pydantic's lax mode reads JSON true/false as 1/0. Not Strict(): that would also refuse 1.0,
    # which JSON Schema counts as an integer.
    if isinstance(value, bool):
        raise ValueError("must be a number, not true or false")  # noqa: TRY004 — pydantic turns only ValueError into a 422
    return value


_NotBool = BeforeValidator(_not_bool)

DbId = Annotated[int, Field(ge=1, le=_MAX_INT), _NotBool]
"""A row id in a request body."""

PositiveInt = Annotated[int, Field(ge=1, le=_MAX_INT), _NotBool]
"""A stored count such as an amount or page number."""

Minutes = Annotated[int, Field(ge=0, le=_MAX_INT), _NotBool]
"""A duration in whole minutes; 0 is allowed (no resting time)."""

Denominator = Annotated[Literal[1, 2, 3, 4, 8], _NotBool]
"""The denominators an ingredient amount may use: halves, thirds, quarters, eighths."""


def _iso_text(value: object) -> object:
    # Lax mode reads a number as a Unix timestamp. Not Strict(): FastAPI validates JSON in Python mode, where that refuses text too.
    if not isinstance(value, str):
        raise ValueError("must be an ISO date such as 2026-11-23")  # noqa: TRY004 — pydantic turns only ValueError into a 422
    return value


Day = Annotated[date, BeforeValidator(_iso_text)]
"""A calendar day in a request body, as an ISO date."""

IdPath = Annotated[int, Path(ge=1, le=_MAX_INT)]
"""A row id in the URL path."""

# A pattern, not pydantic's HttpUrl, so the URL is stored exactly as typed.
# http(s) only: the frontend renders it as a link, and javascript: would run.
# ASCII whitespace spelled out: \s is Unicode-aware in pydantic but not in the JSON Schema
# fuzzers generate from, so the two disagreed on characters like U+0085 (#70).
SourceUrl = Annotated[str, Field(max_length=2048, pattern=r"^https?://[^ \t\n\r\f\v/]+[^ \t\n\r\f\v]*$")]
"""A link to where a recipe came from."""

# The pattern documents "not blank" in OpenAPI so the fuzzer stops sending "\n". It lists the
# characters Python strips but a JSON Schema \s misses; after the strip it never rejects anything.
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"[^\s\x1c-\x1f\x85]")]
"""A required name or text in a write schema: trimmed, and blank is a 422.
Read schemas keep plain `str` so rows saved blank before this rule still load."""

MIN_PASSWORD_LENGTH = 8
# Login is public, and each failed username is held in memory for the lockout window (#143).
MAX_USERNAME_LENGTH = 150
MAX_PASSWORD_LENGTH = 1024
# Checking a password is looser, only bounding scrypt's input, so passwords set before the cap still work.
MAX_LOGIN_PASSWORD_LENGTH = 4096

NewPassword = Annotated[SecretStr, Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)]
"""A password being set. Login takes any string, so older short passwords still work."""


def _assume_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


UtcDatetime = Annotated[datetime, AfterValidator(_assume_utc)]
"""SQLite drops tzinfo; stored timestamps are UTC (CURRENT_TIMESTAMP), so say so.
Without an offset, browsers parse the value as local time."""


def _reject_null(value: object) -> object:
    if value is None:
        raise ValueError("must not be null; omit the field to leave it unchanged")
    return value


_T = TypeVar("_T")

# A TypeVar alias, not `type Omittable[T]`, which pydantic would emit as a $ref per use.
# None stays in the union only so `= None` type-checks; the validator rejects it at runtime.
Omittable = Annotated[_T | SkipJsonSchema[None], BeforeValidator(_reject_null)]
"""An update field for a NOT NULL column: leave it out to keep the value, but an
explicit null is a 422 rather than reaching the database as a 409. Defaults
aren't validated, so `= None` still marks the field as unset."""


def _jpeg(value: str) -> str:
    try:
        is_jpeg = base64.b64decode(value, validate=True).startswith(b"\xff\xd8\xff")
    except ValueError:  # binascii.Error, or non-ASCII text
        is_jpeg = False
    if not is_jpeg:
        raise ValueError("must be a base64 JPEG")
    return value


# The Claude API takes images up to 5 MB; capping the base64 text at 5 MB keeps each decoded
# photo under 3.75 MB. The browser sends JPEGs of at most 3.75 MP (import photos) or 1600px
# (recipe images), well under that.
JpegBase64 = Annotated[str, Field(max_length=5_000_000), AfterValidator(_jpeg)]
"""A JPEG from the browser's toJpeg, base64 without the data: prefix: an import photo or a recipe image."""
