"""Bank statements in the three formats an Egyptian office actually receives.

OFX comes from the bank's web portal, MT940 from SWIFT-era business banking, and
CAMT.053 is the ISO 20022 replacement. All three are read into one record so
reconciliation never has to ask which file it is holding.

The sample files in the tests are built from the published specifications
(SWIFT MT940 and ISO 20022 CAMT.053), not from a real bank statement; a real
sample is still needed to confirm each bank's own dialect.
"""

from __future__ import annotations

from omni.bank.camt053 import read_camt053
from omni.bank.model import BankTransaction, StatementError, StatementRead, money
from omni.bank.mt940 import read_mt940
from omni.bank.ofx import read_ofx
from omni.bank.read import detect_format, read_statement

__all__ = [
    "BankTransaction",
    "StatementError",
    "StatementRead",
    "detect_format",
    "money",
    "read_camt053",
    "read_mt940",
    "read_ofx",
    "read_statement",
]
