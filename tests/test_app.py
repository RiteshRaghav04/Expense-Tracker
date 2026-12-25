import os
import tempfile

os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mkdtemp() + "/test.db"

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def upload(body):
    return client.post("/api/import", files={"file": ("a.csv", body)})


def test_bad_row_saves_nothing():
    r = upload("date,description,amount\n2026-01-01,uber ride,100\nbad,x,5")
    assert r.status_code == 400
    assert client.get("/api/summary?month=2026-01").json()["transactions"] == []


def test_duplicates_and_budget_alert():
    r = upload("date,description,amount\n2026-02-01,uber ride,500\n2026-02-01,uber ride,500")
    assert r.json() == {"added": 1, "duplicates": 1}
    client.put("/api/budgets", json={"category": "Travel", "amount": 100})
    data = client.get("/api/summary?month=2026-02").json()
    assert data["expense"] == 500
    assert any("over budget" in a for a in data["alerts"])


def test_subscription_is_deducted_once():
    from datetime import date
    today = date.today().isoformat()
    plan = {"name": "Netflix", "amount": 499, "cycle": "monthly", "next_due": today}
    assert client.post("/api/subscriptions", json=plan).status_code == 200
    for _ in range(2):
        data = client.get("/api/summary").json()
    charges = [t for t in data["transactions"] if t["description"].startswith("Netflix")]
    assert len(charges) == 1
    assert data["subscriptions"][0]["next_due"] > today
    assert client.get("/static/app.js").status_code == 200


def test_emi_savings_statement_budget():
    from datetime import date
    today = date.today().isoformat()
    loan = {"name": "Phone", "amount": 1000, "next_due": today, "months_left": 1}
    assert client.post("/api/emis", json=loan).status_code == 200
    saving = {"date": today, "kind": "SIP", "name": "Index", "amount": 500}
    assert client.post("/api/savings", json=saving).status_code == 200
    data = client.get("/api/summary").json()
    assert data["emis"][0]["months_left"] == 0 and data["total_saved"] == 500
    page = client.get(f"/api/statement?start={today}&end={today}")
    assert "Phone (EMI" in page.text
    assert client.delete("/api/budgets/Travel").status_code == 200


def test_savings_count_as_expense_and_plan():
    from datetime import date
    before = client.get("/api/summary").json()
    saving = {"date": date.today().isoformat(), "kind": "SIP", "name": "Gold", "amount": 250}
    client.post("/api/savings", json=saving)
    after = client.get("/api/summary").json()
    assert after["expense"] == before["expense"] + 250
    assert after["total_expense"] == before["total_expense"]  # balance not deducted twice
    assert after["plan"]["sip"] == before["plan"]["sip"] + 250
