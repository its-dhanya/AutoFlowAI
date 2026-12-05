"""Convert raw CSV strings according to the mapped SQLAlchemy column types."""
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import Boolean, Date, Integer, Numeric, SmallInteger, String, Text
from sqlalchemy.schema import Column


class ValueConversionError(ValueError):
    pass


def convert_value(raw_value: str | None, column: Column):
    if raw_value is None:
        raise ValueConversionError("value is missing")

    if raw_value == "":
        if column.nullable:
            return None
        raise ValueConversionError("required value is empty")

    sql_type = column.type
    if isinstance(sql_type, Boolean):
        value = raw_value.strip().casefold()
        if value in ("1", "true"):
            return True
        if value in ("0", "false"):
            return False
        raise ValueConversionError("expected boolean value 0, 1, true, or false")

    if isinstance(sql_type, Date):
        try:
            return date.fromisoformat(raw_value.strip())
        except ValueError as exc:
            raise ValueConversionError("expected an ISO date in YYYY-MM-DD format") from exc

    if isinstance(sql_type, Numeric):
        try:
            value = Decimal(raw_value.strip())
        except InvalidOperation as exc:
            raise ValueConversionError("expected a decimal number") from exc
        if not value.is_finite():
            raise ValueConversionError("decimal value must be finite")

        precision = sql_type.precision
        scale = sql_type.scale
        if precision is not None and scale is not None:
            if value.as_tuple().exponent < -scale:
                raise ValueConversionError(
                    f"value exceeds the column's {scale}-decimal scale"
                )
            if abs(value) >= Decimal(10) ** (precision - scale):
                raise ValueConversionError(
                    f"value exceeds the column's NUMERIC({precision},{scale}) precision"
                )
        return value

    if isinstance(sql_type, SmallInteger):
        try:
            value = int(raw_value.strip())
        except ValueError as exc:
            raise ValueConversionError("expected an integer") from exc
        if not -32768 <= value <= 32767:
            raise ValueConversionError("integer is outside the SMALLINT range")
        return value

    if isinstance(sql_type, Integer):
        try:
            value = int(raw_value.strip())
        except ValueError as exc:
            raise ValueConversionError("expected an integer") from exc
        if not -2147483648 <= value <= 2147483647:
            raise ValueConversionError("integer is outside the INTEGER range")
        return value

    if isinstance(sql_type, (Text, String)):
        return raw_value

    raise ValueConversionError(f"unsupported SQLAlchemy column type: {sql_type!r}")
