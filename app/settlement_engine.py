from app.currency_utils import as_money


def _cents(amount):
    whole, fraction = str(amount).split(".", 1)
    return int(whole) * 100 + int(fraction)


def balances_for(expenses, members):
    balances = {member: 0 for member in members}
    for expense in expenses:
        amount_cents = _cents(expense["amount"])
        participants = expense["participants"] or list(members)
        if not participants:
            continue

        balances[expense["payer"]] = balances.get(expense["payer"], 0) + amount_cents
        whole_rupees, remainder_cents = divmod(amount_cents, 100)
        base_share, leftover = divmod(whole_rupees, len(participants))
        for index, person in enumerate(participants):
            share = base_share * 100 + (100 if index < leftover else 0)
            if remainder_cents:
                share += 1 if index < remainder_cents else 0
            balances[person] = balances.get(person, 0) - share
    return balances


def settle(expenses, members):
    balances = balances_for(expenses, members)
    debtors = sorted(
        ((-amount, name) for name, amount in balances.items() if amount < 0),
        key=lambda item: item[1],
    )
    creditors = sorted(
        ((amount, name) for name, amount in balances.items() if amount > 0),
        key=lambda item: item[1],
    )

    transfers = []
    debtor_index = 0
    creditor_index = 0
    while debtor_index < len(debtors) and creditor_index < len(creditors):
        owed, debtor = debtors[debtor_index]
        due, creditor = creditors[creditor_index]
        paid = min(owed, due)
        transfers.append(
            {
                "from": debtor,
                "to": creditor,
                "amount": as_money(f"{paid // 100}.{paid % 100:02d}"),
            }
        )

        owed -= paid
        due -= paid
        debtors[debtor_index] = (owed, debtor)
        creditors[creditor_index] = (due, creditor)
        if owed == 0:
            debtor_index += 1
        if due == 0:
            creditor_index += 1

    return transfers
