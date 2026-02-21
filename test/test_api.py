"""
Test type: API integration tests (FastAPI TestClient)
Validation:
1) Parse endpoint computes ceiling/remanent correctly
2) Validator endpoint separates duplicates and invalid values
3) Returns endpoint computes k-range aggregation and metrics
Command: pytest -q
"""

from fastapi.testclient import TestClient

from app.main import app


def test_parse_transactions() -> None:
    """Validate transaction parse endpoint computes expected derived fields."""
    client = TestClient(app)
    payload = [
        {"date": "2023-10-12 20:15:30", "amount": 250},
        {"date": "2023-02-28 15:49:20", "amount": 375},
    ]

    response = client.post("/blackrock/challenge/v1/transactions:parse", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data[0]["ceiling"] == 300.0
    assert data[0]["remanent"] == 50.0
    assert data[1]["ceiling"] == 400.0
    assert data[1]["remanent"] == 25.0


def test_validator_classification() -> None:
    """Validate classifier behavior for valid, invalid, and duplicate parsed transactions."""
    client = TestClient(app)
    payload = {
        "wage": 50000,
        "transactions": [
            {"date": "2023-01-15 10:30:00", "amount": 2000, "ceiling": 2000, "remanent": 0},
            {"date": "2023-01-15 10:30:00", "amount": 2000, "ceiling": 2000, "remanent": 0},
            {"date": "2023-07-10 09:15:00", "amount": -250, "ceiling": 200, "remanent": 30},
        ],
    }
    response = client.post("/blackrock/challenge/v1/transactions:validator", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert len(data["valid"]) == 1
    assert len(data["duplicates"]) == 1
    assert len(data["invalid"]) == 1


def test_nps_returns_flow() -> None:
    """Validate returns endpoint processes q/p/k periods and returns savings results."""
    client = TestClient(app)
    payload = {
        "age": 29,
        "wage": 50000,
        "inflation": 5.5,
        "q": [{"fixed": 0, "start": "2023-07-01 00:00:00", "end": "2023-07-31 23:59:59"}],
        "p": [{"extra": 25, "start": "2023-10-01 08:00:00", "end": "2023-12-31 19:59:59"}],
        "k": [
            {"start": "2023-03-01 00:00:00", "end": "2023-11-30 23:59:59"},
            {"start": "2023-01-01 00:00:00", "end": "2023-12-31 23:59:59"},
        ],
        "transactions": [
            {"date": "2023-10-12 20:15:30", "amount": 250},
            {"date": "2023-02-28 15:49:20", "amount": 375},
            {"date": "2023-07-01 21:59:00", "amount": 620},
            {"date": "2023-12-17 08:09:45", "amount": 480},
        ],
    }
    response = client.post("/blackrock/challenge/v1/returns:nps", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["totalTransactionAmount"] == 1725.0
    assert data["totalCeiling"] == 1900.0
    assert len(data["savingsByDates"]) == 2
    assert data["savingsByDates"][0]["amount"] == 75.0
    assert data["savingsByDates"][1]["amount"] == 145.0

