"""Exact toman amounts; source text remains available for display and auditing."""

import re
import unicodedata
from decimal import Decimal, InvalidOperation, localcontext


PRICE_FIELDS = ("total_price", "price_per_meter")


def parse_toman_v1(value):
    """Return Decimal(24, 2) tomans or None for unspecified/negotiable prices.

    Frozen conversion contract used by migration 0004. Keep this version intact
    when introducing a future parser; add a new version instead.
    """
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("Price must be a monetary amount")
    factor = Decimal(1)
    with localcontext() as context:
        context.prec = max(80, len(str(value)) + 32)
        if isinstance(value, Decimal):
            amount = value
        else:
            if not isinstance(value, (str, int, float)):
                raise ValueError("Price must be text or a number")
            text = unicodedata.normalize("NFKC", str(value))
            text = "".join(char for char in text if unicodedata.category(char) != "Cf")
            text = text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يك", "01234567890123456789یک"))
            text = " ".join(text.split())
            if text in ("", "-", "—", "–", "توافقی", "قیمت توافقی", "نامشخص", "تماس بگیرید"):
                return None
            currency = re.search(r"\s*(تومان|تومن|ریال|IRT|IRR)$", text, re.IGNORECASE)
            if currency:
                if currency[1].lower() in ("ریال", "irr"):
                    factor = Decimal("0.1")
                text = text[:currency.start()].strip()
            if text in ("رایگان", "مجانی"):
                return Decimal("0.00")
            number = r"(?:[0-9]{1,3}(?:[,٬ ][0-9]{3})+|[0-9]+)(?:[.٫][0-9]+)?"

            def numeric(token):
                return Decimal(re.sub(r"[,٬ ]", "", token).replace("٫", "."))

            if re.fullmatch(number, text):
                amount = numeric(text)
            else:
                units = {"هزار": Decimal(1000), "میلیون": Decimal(1000000), "میلیارد": Decimal(1000000000)}
                amount, position, previous_unit = Decimal(0), 0, Decimal("Infinity")
                for term in re.finditer(rf"({number})\s*(میلیارد|میلیون|هزار)", text):
                    separator = text[position:term.start()].strip()
                    if separator not in (("",) if position == 0 else ("", "و")):
                        raise ValueError("Unrecognized price text")
                    unit = units[term[2]]
                    if unit >= previous_unit:
                        raise ValueError("Ambiguous price multipliers")
                    amount += numeric(term[1]) * unit
                    position, previous_unit = term.end(), unit
                if not position or text[position:].strip():
                    raise ValueError("Unrecognized price text")
            amount *= factor
        if not amount.is_finite() or amount < 0 or amount >= Decimal("1e22"):
            raise ValueError("Price must be finite, nonnegative and fit Decimal(24, 2)")
        try:
            quantized = amount.quantize(Decimal("0.01"))
        except InvalidOperation as error:
            raise ValueError("Price exceeds supported precision") from error
        if quantized != amount:
            raise ValueError("Price has more than two fractional toman digits")
        return quantized


def format_toman(value, empty=""):
    amount = parse_toman_v1(value)
    if amount is None:
        return empty
    text = format(amount, ",.2f").rstrip("0").rstrip(".")
    return text.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")) + " تومان"


def display_price(value, raw_data, field, empty=""):
    """Reuse original formatting only when it still describes the stored amount."""
    raw_data = raw_data if isinstance(raw_data, dict) else {}
    backup = raw_data.get("_decimal_prices_v1", {})
    backup = backup.get("fields", {}) if isinstance(backup, dict) else {}
    for original in (backup.get(field), raw_data.get(field)):
        if isinstance(original, str) and original.strip():
            try:
                if parse_toman_v1(original) == value:
                    return original
            except ValueError:
                pass
    return format_toman(value, empty=empty)
