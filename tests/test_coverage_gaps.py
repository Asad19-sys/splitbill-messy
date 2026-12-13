import os
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.currency_utils import as_money, to_float
from app.main import create_app
from app.settlement_engine import balances_for


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", os.path.join(tmp_path, "gaps.db"))
    return TestClient(create_app())


@pytest.fixture
def group_id(client):
    created = client.post("/groups", json={"name": "Trip", "participants": ["Asha", "Dev"]})
    return created.json()["id"]


def test_zero_amount_is_rejected():
    with pytest.raises(ValueError):
        to_float("0.00")


def test_as_money_accepts_numbers():
    assert as_money(5) == "5.00"
    assert as_money(12.5) == "12.50"


def test_as_money_rejects_bad_values():
    with pytest.raises(ValueError):
        as_money(object())
    with pytest.raises(ValueError):
        as_money(Decimal("NaN"))


def test_balances_skip_expense_with_nobody():
    expense = {"payer": "Asha", "amount": "10.00", "participants": []}
    assert balances_for([expense], []) == {}


def test_paise_remainder_goes_to_earlier_names(client, group_id):
    body = {"payer": "Asha", "amount": "10.01", "description": "tea"}
    assert client.post(f"/groups/{group_id}/expenses", json=body).status_code == 201
    transfers = client.get(f"/groups/{group_id}/settlement").json()["transfers"]
    assert transfers == [{"from": "Dev", "to": "Asha", "amount": "5.00"}]


@pytest.mark.parametrize(
    "body",
    [
        {"payer": "", "amount": "10.00", "description": "x"},
        {"payer": 7, "amount": "10.00", "description": "x"},
        {"payer": "Asha", "amount": "10.00"},
        {"payer": "Asha", "amount": "10.00", "description": 5},
        {"payer": "Asha", "amount": "10.00", "description": "x", "participants": []},
        {"payer": "Asha", "amount": "10.00", "description": "x", "participants": "Dev"},
        {"payer": "Asha", "amount": "10.00", "description": "x", "participants": [" "]},
        {"payer": "Asha", "amount": "10.00", "description": "x", "participants": [3]},
    ],
)
def test_bad_expense_is_a_client_error(client, group_id, body):
    response = client.post(f"/groups/{group_id}/expenses", json=body)
    assert response.status_code in (400, 422)


def test_non_object_expense_body_is_a_client_error(client, group_id):
    response = client.post(f"/groups/{group_id}/expenses", json=["Asha"])
    assert response.status_code in (400, 422)


def test_summary_for_missing_group_is_404(client):
    assert client.get("/groups/999/summary").status_code == 404


@pytest.mark.parametrize("body", [["Trip"], {"name": "Trip"}, {"name": "Trip", "participants": []}])
def test_bad_group_body_is_a_client_error(client, body):
    assert client.post("/groups", json=body).status_code in (400, 422)