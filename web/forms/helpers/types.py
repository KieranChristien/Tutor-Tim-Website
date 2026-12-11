import re
from typing import Literal, NewType

# ------------------------------------------------------------------------------------------------------
# Auto-Complete
# ------------------------------------------------------------------------------------------------------

AutoCompleteToken = Literal[
    # Name
    "name",
    "honorific-prefix",
    "given-name",
    "additional-name",
    "family-name",
    "honorific-suffix",
    "nickname",

        # Account
    "username",
    "new-password",
    "current-password",
    "one-time-code",

        # Organisation
    "organization-title",
    "organization",

        # Contact
    "email",
    "impp",

        # Phone
    "tel",
    "tel-country-code",
    "tel-national",
    "tel-area-code",
    "tel-local",
    "tel-local-prefix",
    "tel-local-suffix",
    "tel-extension",

        # Address
    "street-address",
    "address-line1",
    "address-line2",
    "address-line3",
    "address-level4",
    "address-level3",
    "address-level2",
    "address-level1",
    "postal-code",
    "country",
    "country-name",

        # Credit card
    "cc-name",
    "cc-given-name",
    "cc-additional-name",
    "cc-family-name",
    "cc-number",
    "cc-exp",
    "cc-exp-month",
    "cc-exp-year",
    "cc-csc",
    "cc-type",

        # Transactions
    "transaction-currency",
    "transaction-amount",

        # Other
    "language",
    "bday",
    "bday-day",
    "bday-month",
    "bday-year",
    "sex",
    "url",
    "photo",

        # Web authentication
    "webauthn",

        # Grouping
    "shipping",
    "billing",

        # Contact types
    "home",
    "work",
    "mobile",
    "fax",
    "pager",
]

SectionToken = NewType("SectionToken", str)

AutocompletePart = AutoCompleteToken | SectionToken


def section_token(name: str) -> SectionToken:
    if not re.fullmatch(r"[a-zA-Z0-9]+", name):
        raise ValueError(
            "Section names must contain only letters and numbers.",
        )

    return SectionToken(f"section-{name}")
