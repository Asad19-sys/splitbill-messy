import re
from decimal import Decimal, InvalidOperation

_RUPEE_AMOUNT = re.compile(r"^(?:0|[1-9][0-9]*)\.([0-9]{2})$")


def to_float(value):
    if not isinstance(value, str) or _RUPEE_AMOUNT.fullmatch(value) is None:
        raise ValueError("amount")
    amount = Decimal(value)
    if amount <= 0:
        raise ValueError("amount")
    return amount


def round_rupees(value):
    return to_float(value)


def as_money(value):
    if isinstance(value, str):
        amount = to_float(value)
    elif isinstance(value, Decimal):
        amount = value
    else:
        try:
            amount = Decimal(str(value))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("amount") from exc
    if not amount.is_finite():
        raise ValueError("amount")
    return f"{amount:.2f}"