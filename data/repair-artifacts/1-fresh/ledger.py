BUSINESS_FIELDS = ("kind", "account", "amount", "to")


class LedgerError(ValueError):
    """ValueError that also carries the index of the offending event."""

    def __init__(self, message, index):
        super().__init__(message)
        self.index = index


def _check_amount(amount):
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise ValueError("amount must be a positive integer")


def _check_id(event_id):
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("id must be a non-empty string")


def _fingerprint(event):
    return tuple(event.get(field) for field in BUSINESS_FIELDS)


def credit(balances, account, amount):
    _check_amount(amount)
    balances[account] = balances.get(account, 0) + amount
    return balances


def debit(balances, account, amount):
    _check_amount(amount)
    balances[account] = balances.get(account, 0) - amount
    return balances


def transfer(balances, account, to, amount):
    _check_amount(amount)
    if account == to:
        raise ValueError("cannot transfer to the same account")
    if balances.get(account, 0) < amount:
        raise ValueError("insufficient balance for account %r" % account)
    # Both sides are validated above, so the mutation below is atomic.
    balances[account] = balances.get(account, 0) - amount
    balances[to] = balances.get(to, 0) + amount
    return balances


def apply_events(events):
    balances = {}
    seen = {}
    for index, event in enumerate(events):
        try:
            _check_id(event.get("id"))
            fingerprint = _fingerprint(event)
            if event["id"] in seen:
                if seen[event["id"]] != fingerprint:
                    raise ValueError(
                        "event id %r was replayed with different fields"
                        % event["id"]
                    )
                continue
            kind = event["kind"]
            if kind == "credit":
                credit(balances, event["account"], event["amount"])
            elif kind == "debit":
                debit(balances, event["account"], event["amount"])
            elif kind == "transfer":
                transfer(balances, event["account"], event["to"], event["amount"])
            else:
                raise ValueError("unknown event kind")
            seen[event["id"]] = fingerprint
        except ValueError as exc:
            raise LedgerError(str(exc), index) from exc
    return balances
