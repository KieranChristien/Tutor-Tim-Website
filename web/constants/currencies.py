"""Currency configuration for Tutor Tim."""

from typing import Final


# The currency in which all prices are stored and charged.
BASE_CURRENCY: Final[str] = "USD"

# The currency displayed when no visitor preference is available.
DEFAULT_DISPLAY_CURRENCY: Final[str] = BASE_CURRENCY

# The locale used to format displayed currency values.
DEFAULT_CURRENCY_LOCALE: Final[str] = "en_US"
