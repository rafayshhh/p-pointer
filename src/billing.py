"""Conservative request admission ledger. Not a provider billing-account hard cap."""
from decimal import Decimal
from threading import Lock
import uuid


def money(value):
    result = Decimal(str(value))
    if not result.is_finite() or result < 0:
        raise ValueError("Money must be finite and nonnegative")
    return result


class SpendLedger:
    def __init__(self, limit=None, spent=0):
        self.limit = money(limit) if limit is not None else None
        self.spent = money(spent)
        self.pending = {}
        self.lock = Lock()
        self.by_provider = {}
        self.on_change = None

    def reserve(self, amount, provider):
        amount = money(amount)
        with self.lock:
            if self.limit is not None and self.spent + sum(v[0] for v in self.pending.values()) + amount > self.limit:
                from .providers import ProviderError
                raise ProviderError("spending_budget")
            ticket = uuid.uuid4().hex
            self.pending[ticket] = (amount, provider)
        if self.on_change: self.on_change()
        return ticket

    def settle(self, ticket, actual=None):
        # Failed/unknown billing conservatively consumes the reservation.
        with self.lock:
            reserved, provider = self.pending.pop(ticket)
            charge = reserved if actual is None else money(actual)
            self.spent += charge
            self.by_provider[provider] = self.by_provider.get(provider, Decimal(0)) + charge
        if self.on_change: self.on_change()

    def snapshot(self):
        with self.lock:
            return {"spent_usd": str(self.spent), "reserved_usd": str(sum(v[0] for v in self.pending.values())),
                    "limit_usd": str(self.limit) if self.limit is not None else None,
                    "by_provider": {k: str(v) for k, v in self.by_provider.items()}}
