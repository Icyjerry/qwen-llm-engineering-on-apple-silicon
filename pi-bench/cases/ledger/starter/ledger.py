def apply_events(events):
    balances = {}
    for event in events:
        account = event["account"]
        amount = event["amount"]
        if event["kind"] == "credit":
            balances[account] = balances.get(account, 0) + amount
        elif event["kind"] == "debit":
            balances[account] = balances.get(account, 0) - amount
        else:
            raise ValueError("unknown event kind")
    return balances
