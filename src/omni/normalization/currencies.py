"""The ISO 4217 table the normalizer checks a currency against.

Two different facts are kept apart on purpose:

* whether a three-letter code is an ISO 4217 currency at all, and
* how many decimal places that currency legally has.

The first is a long, stable list. The second is only asserted for the currencies
this platform reads today; for any other code the normalizer says "precision not
declared" instead of assuming two places, because assuming the precision is how
a three-decimal dinar becomes a rounded guess.
"""

from __future__ import annotations

from typing import Final

#: Active ISO 4217 codes, read on 2026-12-09. A code outside this list is
#: reported as "not in the table", never silently accepted as a currency.
ISO_4217_CODES: Final[frozenset[str]] = frozenset(
    [
    "AED", "AFN", "ALL", "AMD", "ANG", "AOA", "ARS", "AUD", "AWG",
    "AZN", "BAM", "BBD", "BDT", "BGN", "BHD", "BIF", "BMD", "BND",
    "BOB", "BOV", "BRL", "BSD", "BTN", "BWP", "BYN", "BZD", "CAD",
    "CDF", "CHE", "CHF", "CHW", "CLF", "CLP", "CNY", "COP", "COU",
    "CRC", "CUP", "CVE", "CZK", "DJF", "DKK", "DOP", "DZD", "EGP",
    "ERN", "ETB", "EUR", "FJD", "FKP", "GBP", "GEL", "GHS", "GIP",
    "GMD", "GNF", "GTQ", "GYD", "HKD", "HNL", "HTG", "HUF", "IDR",
    "ILS", "INR", "IQD", "IRR", "ISK", "JMD", "JOD", "JPY", "KES",
    "KGS", "KHR", "KMF", "KPW", "KRW", "KWD", "KYD", "KZT", "LAK",
    "LBP", "LKR", "LRD", "LSL", "LYD", "MAD", "MDL", "MGA", "MKD",
    "MMK", "MNT", "MOP", "MRU", "MUR", "MVR", "MWK", "MXN", "MXV",
    "MYR", "MZN", "NAD", "NGN", "NIO", "NOK", "NPR", "NZD", "OMR",
    "PAB", "PEN", "PGK", "PHP", "PKR", "PLN", "PYG", "QAR", "RON",
    "RSD", "RUB", "RWF", "SAR", "SBD", "SCR", "SDG", "SEK", "SGD",
    "SHP", "SLE", "SOS", "SRD", "SSP", "STN", "SVC", "SYP", "SZL",
    "THB", "TJS", "TMT", "TND", "TOP", "TRY", "TTD", "TWD", "TZS",
    "UAH", "UGX", "USD", "USN", "UYI", "UYU", "UYW", "UZS", "VED",
    "VES", "VND", "VUV", "WST", "XAF", "XAG", "XAU", "XBA", "XBB",
    "XBC", "XBD", "XCD", "XDR", "XOF", "XPD", "XPF", "XPT", "XSU",
    "XTS", "XUA", "XXX", "YER", "ZAR", "ZMW",
    ]
)

#: Minor units for the currencies this platform reads. A code absent here has an
#: undeclared precision, and the normalizer refuses to round it.
MINOR_UNITS: Final[dict[str, int]] = {
    "AED": 2,
    "BHD": 3,
    "CHF": 2,
    "CNY": 2,
    "DZD": 2,
    "EGP": 2,
    "EUR": 2,
    "GBP": 2,
    "INR": 2,
    "IQD": 3,
    "JOD": 3,
    "JPY": 0,
    "KRW": 0,
    "KWD": 3,
    "LBP": 2,
    "LYD": 3,
    "MAD": 2,
    "OMR": 3,
    "QAR": 2,
    "SAR": 2,
    "SDG": 2,
    "SYP": 2,
    "TND": 3,
    "TRY": 2,
    "USD": 2,
    "YER": 2,
}

#: Arabic names for the same currencies, so a message can name the currency.
NAMES_AR: Final[dict[str, str]] = {
    "AED": "درهم إماراتي",
    "BHD": "دينار بحريني",
    "EGP": "جنيه مصري",
    "EUR": "يورو",
    "GBP": "جنيه إسترليني",
    "IQD": "دينار عراقي",
    "JOD": "دينار أردني",
    "JPY": "ين ياباني",
    "KWD": "دينار كويتي",
    "LYD": "دينار ليبي",
    "OMR": "ريال عماني",
    "QAR": "ريال قطري",
    "SAR": "ريال سعودي",
    "SDG": "جنيه سوداني",
    "SYP": "ليرة سورية",
    "TND": "دينار تونسي",
    "USD": "دولار أمريكي",
    "YER": "ريال يمني",
}


def is_iso_currency(code: str) -> bool:
    """True when the code is an active ISO 4217 currency code."""
    return code.strip().upper() in ISO_4217_CODES


def minor_units(code: str) -> int | None:
    """The declared number of decimal places, or ``None`` when not declared."""
    return MINOR_UNITS.get(code.strip().upper())


def name_ar(code: str) -> str:
    """The Arabic name of a currency, or the code itself when unnamed."""
    return NAMES_AR.get(code.strip().upper(), code.strip().upper())
