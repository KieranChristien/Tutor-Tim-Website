from __future__ import annotations

from decimal import Decimal, InvalidOperation

from babel.numbers import format_currency as babel_format_currency

from web.constants.currencies import DEFAULT_CURRENCY_LOCALE


def format_money(
    amount: Decimal,
    currency_code: str,
    *,
    locale: str = DEFAULT_CURRENCY_LOCALE,
) -> str:
    """
    Format a monetary amount using its ISO 4217 currency code.

    Babel determines the symbol, symbol placement, decimal separator,
    grouping separator and currency precision from the selected locale.

    The amount is not converted into another currency.
    """

    if isinstance(amount, bool):
        raise ValueError("The monetary amount must be a valid number.")

    if not isinstance(amount, Decimal):
        try:
            amount = Decimal(str(amount))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError(
                "The monetary amount must be a valid number.",
            ) from exc

    if not amount.is_finite():
        raise ValueError(
            "The monetary amount must be finite.",
        )

    if not isinstance(currency_code, str):
        raise ValueError(
            "A valid currency code is required.",
        )

    currency_code = currency_code.strip().upper()

    if (
            len(currency_code) != 3
            or not currency_code.isascii()
            or not currency_code.isalpha()
    ):
        raise ValueError(
            "The currency code must be a three-letter ISO 4217 code.",
        )

    if not isinstance(locale, str) or not locale.strip():
        raise ValueError(
            "A valid currency formatting locale is required.",
        )

    return babel_format_currency(
        amount,
        currency_code,
        locale=locale,
        currency_digits=True,
        decimal_quantization=True,
        group_separator=True,
    )
