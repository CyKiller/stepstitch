"""Transfer logic for the demo bank."""

from decimal import Decimal


class LedgerError(Exception):
    """The ledger refused the posting."""


class Ledger:
    """A tiny in-memory ledger. It only accepts amounts in whole cents."""

    def __init__(self):
        self.entries = []

    def post(self, account_id, amount):
        exponent = Decimal(repr(float(amount))).as_tuple().exponent
        if isinstance(exponent, int) and exponent < -2:
            raise LedgerError(f"amount {amount} has more than 2 decimal places")
        self.entries.append((account_id, amount))


ledger = Ledger()


def transfer(account_id, amount):
    ledger.post(account_id, amount)
    return {"status": "ok", "reference": "DB-000123"}
