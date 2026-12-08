BUSINESS_FIELDS = ("kind", "account", "amount", "to")


class LedgerError(ValueError):
    """ValueError that carries the index of the offending event."""

    def __init__(self, message, index=None):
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


def _require(event, field):
    if field not in event:
        raise ValueError("event is missing field %r" % field)
    return event[field]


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
                    raise LedgerError(
                        "event id %r was replayed with different fields"
                        % event["id"],
                        index,
                    )
                continue
            kind = _require(event, "kind")
            account = _require(event, "account")
            amount = _require(event, "amount")
            if kind == "credit":
                credit(balances, account, amount)
            elif kind == "debit":
                debit(balances, account, amount)
            elif kind == "transfer":
                to = _require(event, "to")
                transfer(balances, account, to, amount)
            else:
                raise ValueError("unknown event kind")
            seen[event["id"]] = fingerprint
        except ValueError as exc:
            if not isinstance(exc, LedgerError):
                raise LedgerError(str(exc), index)
            raise
    return balances
