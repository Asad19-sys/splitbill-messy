import os
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.config import currency_label, database_path
from app.currency_utils import as_money, round_rupees, to_float
from app.exceptions import swallow
from app.main import create_app
from app.models import expense_payload, group_payload, transfer_payload


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", os.path.join(tmp_path, "spec.db"))
    return TestClient(create_app())


def create_group(client, participants=None, name="Friday dinner"):
    response = client.post(
        "/groups",
        json={"name": name, "participants": participants or ["Dev", "Rhea", "Asha"]},
    )
    assert response.status_code == 201
    return response.json()["id"]


def add_expense(client, group_id, payer="Asha", amount="100.00", participants=None):
    payload = {"payer": payer, "amount": amount, "description": "dinner"}
    if participants is not None:
        payload["participants"] = participants
    return client.post(f"/groups/{group_id}/expenses", json=payload)


def test_100_dinner_assigns_34_to_dev_and_33_to_rhea(client):
    group_id = create_group(client)
    response = add_expense(client, group_id, participants=["Dev", "Rhea", "Asha"])

    assert response.status_code == 201
    settlement = client.get(f"/groups/{group_id}/settlement").json()["transfers"]
    assert settlement == [
        {"from": "Dev", "to": "Asha", "amount": "34.00"},
        {"from": "Rhea", "to": "Asha", "amount": "33.00"},
    ]


def test_payer_listed_first_keeps_the_leftover(client):
    group_id = create_group(client)
    response = add_expense(client, group_id, participants=["Asha", "Dev", "Rhea"])

    assert response.status_code == 201
    settlement = client.get(f"/groups/{group_id}/settlement").json()["transfers"]
    assert settlement == [
        {"from": "Dev", "to": "Asha", "amount": "33.00"},
        {"from": "Rhea", "to": "Asha", "amount": "33.00"},
    ]


def test_expense_without_participants_uses_group_order(client):
    group_id = create_group(client)
    response = add_expense(client, group_id)

    assert response.status_code == 201
    stored = response.json()
    assert stored["participants"] == ["Dev", "Rhea", "Asha"]
    assert client.get(f"/groups/{group_id}/settlement").json()["transfers"] == [
        {"from": "Dev", "to": "Asha", "amount": "34.00"},
        {"from": "Rhea", "to": "Asha", "amount": "33.00"},
    ]


def test_paying_only_for_yourself_creates_no_transfer(client):
    group_id = create_group(client)
    response = add_expense(client, group_id, payer="Asha", amount="33.00", participants=["Asha"])

    assert response.status_code == 201
    assert client.get(f"/groups/{group_id}/settlement").json()["transfers"] == []


@pytest.mark.parametrize("path", ["/groups/{id}", "/groups/{id}/expenses", "/groups/{id}/settlement"])
def test_missing_group_returns_404(client, path):
    url = path.format(id=999)
    if url.endswith("/expenses"):
        response = client.post(url, json={"payer": "Asha", "amount": "10.00", "description": "cab"})
    else:
        response = client.get(url)
    assert response.status_code == 404


@pytest.mark.parametrize("amount", ["abc", "10.999", "-5", "0"])
def test_invalid_amount_returns_400_or_422(client, amount):
    group_id = create_group(client)
    response = add_expense(client, group_id, amount=amount)
    assert response.status_code in (400, 422)


def test_unknown_payer_returns_400_or_422(client):
    group_id = create_group(client)
    response = add_expense(client, group_id, payer="Nobody")
    assert response.status_code in (400, 422)


def test_unknown_participant_returns_400_or_422(client):
    group_id = create_group(client)
    response = add_expense(client, group_id, participants=["Nobody"])
    assert response.status_code in (400, 422)


def test_blank_group_name_returns_400_or_422(client):
    response = client.post("/groups", json={"name": "  ", "participants": ["Dev"]})
    assert response.status_code in (400, 422)


def test_blank_participant_returns_400_or_422(client):
    response = client.post("/groups", json={"name": "Trip", "participants": ["  "]})
    assert response.status_code in (400, 422)


def test_duplicate_participant_returns_400_or_422(client):
    group_id = create_group(client)
    response = add_expense(client, group_id, participants=["Dev", "Dev"])
    assert response.status_code in (400, 422)


def test_duplicate_group_participant_returns_400_or_422(client):
    response = client.post("/groups", json={"name": "Trip", "participants": ["Dev", "Dev"]})
    assert response.status_code in (400, 422)


def test_obrien_name_is_stored_as_given(client):
    response = client.post("/groups", json={"name": "Trip", "participants": ["O'Brien", "Dev"]})

    assert response.status_code == 201
    group_id = response.json()["id"]
    assert client.get(f"/groups/{group_id}").json()["participants"] == ["O'Brien", "Dev"]


def test_get_group_returns_group(client):
    group_id = create_group(client, name="Trip")
    response = client.get(f"/groups/{group_id}")

    assert response.status_code == 200
    assert response.json() == {
        "id": group_id,
        "name": "Trip",
        "participants": ["Dev", "Rhea", "Asha"],
    }


def test_summary_for_settled_group(client):
    group_id = create_group(client)
    response = client.get(f"/groups/{group_id}/summary")

    assert response.status_code == 200
    assert response.json()["summary"] == "Friday dinner is settled"


def test_summary_for_unsettled_group(client):
    group_id = create_group(client)
    add_expense(client, group_id, participants=["Dev", "Rhea", "Asha"])

    response = client.get(f"/groups/{group_id}/summary")
    assert response.status_code == 200
    assert response.json()["summary"] == (
        "Friday dinner | Dev pays Asha ₹ 34.00 | Rhea pays Asha ₹ 33.00"
    )


def test_currency_unit_functions():
    assert to_float("100.00") == Decimal("100.00")
    assert round_rupees("100.00") == Decimal("100.00")
    assert as_money("100.00") == "100.00"
    assert as_money(Decimal("33.30")) == "33.30"

    for value in ("abc", "10.999", "-5", "0", None, 100):
        with pytest.raises(ValueError):
            to_float(value)


def test_config_unit_functions(monkeypatch):
    monkeypatch.delenv("SPLITBILL_DB", raising=False)
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.delenv("SPLITBILL_CURRENCY", raising=False)
    assert database_path() == "splitbill.db"
    assert currency_label() == "₹"

    monkeypatch.setenv("SPLITBILL_DB", "custom.db")
    monkeypatch.setenv("SPLITBILL_CURRENCY", "Rs")
    assert database_path() == "custom.db"
    assert currency_label() == "Rs"


def test_model_unit_functions():
    assert group_payload(1, "Trip", ["Asha", "Dev"]) == {
        "id": 1,
        "name": "Trip",
        "participants": ["Asha", "Dev"],
    }
    assert expense_payload(2, "Asha", "50.00", "cab", ["Asha", "Dev"]) == {
        "id": 2,
        "payer": "Asha",
        "amount": "50.00",
        "description": "cab",
        "participants": ["Asha", "Dev"],
    }
    assert transfer_payload("Dev", "Asha", "34.00") == {
        "from": "Dev",
        "to": "Asha",
        "amount": "34.00",
    }


def test_exception_direct_unit_functions():
    @swallow
    def succeeds():
        return "ok"

    @swallow
    def missing():
        raise LookupError("missing")

    @swallow
    def invalid():
        raise ValueError("amount")

    @swallow
    def broken():
        raise RuntimeError("broken")

    assert succeeds() == "ok"
    assert missing().status_code == 404
    assert invalid().status_code == 400
    assert broken().status_code == 500
