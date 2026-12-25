import calendar
import csv
import html
import io
import math
import threading
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from . import ml
from .db import Budget, Emi, Saving, Session, Subscription, Transaction

app = FastAPI(title="Smart Expense Manager")
PAGE = Path(__file__).parent.parent / "static" / "index.html"
app.mount("/static", StaticFiles(directory=PAGE.parent), name="static")
LOCK = threading.Lock()


class Plan(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    amount: float = Field(ge=0.01, lt=1e9, allow_inf_nan=False)
    cycle: str = Field(pattern="^(monthly|yearly)$")
    next_due: date


def advance(d, day, step=1):
    n = d.year * 12 + d.month - 1 + step
    year, month = n // 12, n % 12 + 1
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


class Loan(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    amount: float = Field(ge=0.01, lt=1e9, allow_inf_nan=False)
    next_due: date
    months_left: int = Field(ge=1, le=600)


class Invest(BaseModel):
    date: date
    kind: str = Field(pattern="^(SIP|FD|Stocks|Mutual funds|Other)$")
    name: str = Field(min_length=1, max_length=80)
    amount: float = Field(ge=0.01, lt=1e9, allow_inf_nan=False)


@app.post("/api/emis")
def add_emi(loan: Loan):
    if loan.next_due < date.today():
        raise HTTPException(400, "Next EMI date must be today or later.")
    with Session.begin() as s:
        s.add(Emi(name=loan.name, amount=Decimal(str(loan.amount)), next_due=loan.next_due,
                  due_day=loan.next_due.day, months_left=loan.months_left))
    charge_due()
    return {"ok": True}


@app.post("/api/savings")
def add_saving(item: Invest):
    if item.date > date.today():
        raise HTTPException(400, "Saving date cannot be in the future.")
    with Session.begin() as s:
        s.add(Saving(date=item.date, kind=item.kind, name=item.name,
                     amount=Decimal(str(item.amount))))
    return {"ok": True}


def drop(model, key_value):
    with Session.begin() as s:
        item = s.get(model, key_value)
        if not item:
            raise HTTPException(404, "Not found")
        s.delete(item)
    return {"ok": True}


@app.delete("/api/emis/{item_id}")
def remove_emi(item_id: int):
    return drop(Emi, item_id)


@app.delete("/api/savings/{item_id}")
def remove_saving(item_id: int):
    return drop(Saving, item_id)


@app.delete("/api/budgets/{category}")
def remove_budget(category: str):
    return drop(Budget, category)


def charge_due():
    """Record an expense for every subscription date that has arrived."""
    with LOCK, Session.begin() as s:
        for p in s.scalars(select(Subscription)):
            while p.next_due <= date.today():
                label = f"{p.name} (subscription #{p.id}, {p.next_due})"
                s.add(Transaction(date=p.next_due, description=label, amount=p.amount,
                                  kind="expense", category="Bills"))
                p.next_due = advance(p.next_due, p.due_day, 1 if p.cycle == "monthly" else 12)
        for e in s.scalars(select(Emi)):
            while e.months_left > 0 and e.next_due <= date.today():
                label = f"{e.name} (EMI #{e.id}, {e.next_due})"
                s.add(Transaction(date=e.next_due, description=label, amount=e.amount,
                                  kind="expense", category="Bills"))
                e.months_left -= 1
                e.next_due = advance(e.next_due, e.due_day)


@app.post("/api/subscriptions")
def add_plan(plan: Plan):
    name = plan.name.strip()
    if not name or plan.next_due < date.today():
        raise HTTPException(400, "Enter a name and a charge date of today or later.")
    with Session.begin() as s:
        s.add(Subscription(name=name, amount=Decimal(str(plan.amount)), cycle=plan.cycle,
                           next_due=plan.next_due, due_day=plan.next_due.day))
    charge_due()
    return {"ok": True}


@app.delete("/api/subscriptions/{sid}")
def remove_plan(sid: int):
    with Session.begin() as s:
        item = s.get(Subscription, sid)
        if not item:
            raise HTTPException(404, "Not found")
        s.delete(item)
    return {"ok": True}


class Entry(BaseModel):
    date: date
    description: str = Field(min_length=1, max_length=200)
    amount: float = Field(gt=0, lt=1e9, allow_inf_nan=False)
    kind: str = Field("expense", pattern="^(income|expense)$")
    category: str = ""
    mode: str = Field("Online", pattern="^(Online|Cash)$")


class Limit(BaseModel):
    category: str
    amount: float = Field(gt=0, lt=1e9, allow_inf_nan=False)


def build(e: Entry):
    description = e.description.strip()
    if not description:
        raise ValueError("description is empty")
    amount = Decimal(str(e.amount)).quantize(Decimal("0.01"))
    if amount <= 0:
        raise ValueError("amount must be at least 0.01")
    if e.kind == "income":
        category = "Income"
    else:
        category = e.category.strip().title() or ml.categorize(description)
        if category not in ml.CATEGORIES:
            raise ValueError(f"category must be one of {ml.CATEGORIES}")
    return Transaction(date=e.date, description=description, amount=amount,
                       kind=e.kind, category=category, mode=e.mode)


def key(t):
    return (t.date, t.description.lower(), Decimal(t.amount).quantize(Decimal("0.01")), t.kind)


def save(items):
    """Save all rows in one transaction, skipping duplicates."""
    with Session.begin() as s:
        seen = {key(t) for t in s.scalars(select(Transaction))}
        added = 0
        for t in items:
            if key(t) not in seen:
                seen.add(key(t))
                s.add(t)
                added += 1
    return {"added": added, "duplicates": len(items) - added}


@app.get("/")
def home():
    return FileResponse(PAGE)


@app.post("/api/transactions")
def add(entry: Entry):
    try:
        return save([build(entry)])
    except (ValueError, IntegrityError) as err:
        raise HTTPException(400, str(err))


@app.delete("/api/transactions/{tid}")
def delete(tid: int):
    with Session.begin() as s:
        item = s.get(Transaction, tid)
        if not item:
            raise HTTPException(404, "Not found")
        s.delete(item)
    return {"deleted": tid}


@app.post("/api/import")
def import_csv(file: UploadFile):
    try:
        df = pd.read_csv(file.file, dtype=str, keep_default_na=False)
        df.columns = df.columns.str.strip().str.lower()
        missing = {"date", "description", "amount"} - set(df.columns)
        if missing:
            raise ValueError(f"missing columns: {', '.join(missing)}")
    except ValueError as err:
        raise HTTPException(400, str(err))
    items = []
    for number, row in enumerate(df.to_dict("records"), start=2):
        try:
            amount = float(row["amount"])
            if not math.isfinite(amount):
                raise ValueError("bad amount")
            items.append(build(Entry(
                date=row["date"].strip(), description=row["description"], amount=amount,
                kind=row.get("type", "").strip().lower() or "expense",
                category=row.get("category", ""),
                mode=row.get("mode", "").strip().title() or "Online")))
        except ValueError as err:
            raise HTTPException(400, f"Line {number}: {err}. Nothing was saved.")
    return save(items)


@app.put("/api/budgets")
def set_budget(limit: Limit):
    if limit.category not in ml.CATEGORIES:
        raise HTTPException(400, "Unknown category")
    with Session.begin() as s:
        s.merge(Budget(category=limit.category, amount=limit.amount))
    return {"ok": True}


TREND = text("""
WITH m AS (
  SELECT substr(CAST(date AS TEXT),1,7) AS month,
         SUM(CASE WHEN kind='income' THEN amount ELSE 0 END) AS income,
         SUM(CASE WHEN kind='expense' THEN amount ELSE 0 END) AS expense
  FROM transactions GROUP BY 1)
SELECT month, income, expense,
       expense - LAG(expense) OVER (ORDER BY month) AS change,
       AVG(expense) OVER (ORDER BY month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS rolling
FROM m ORDER BY month
""")

BURN = text("""
WITH spent AS (
  SELECT category, SUM(amount) AS total FROM transactions
  WHERE kind='expense' AND date >= :start AND date < :end GROUP BY category)
SELECT b.category, b.amount AS budget, COALESCE(s.total,0) AS spent
FROM budgets b LEFT JOIN spent s ON s.category = b.category ORDER BY b.category
""")


def with_savings(r):
    """Count savings as money going out, and work out next month's plan."""
    months = {t["month"]: t for t in r["trend"]}
    for v in r["savings"]:
        key = v["date"][:7]
        row = months.setdefault(key, {"month": key, "income": 0, "expense": 0})
        row["expense"] += v["amount"]
    r["trend"] = [months[m] for m in sorted(months)]
    saved = sum(v["amount"] for v in r["savings"] if v["date"].startswith(r["month"]))
    if saved:
        r["by_category"]["Savings"] = saved
        r["expense"] += saved
    # SIPs repeat monthly: use the latest month that has one (this month or last)
    today = date.today()
    last = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
    sip = 0
    for m in (today.isoformat()[:7], last.isoformat()[:7]):
        sip = sum(v["amount"] for v in r["savings"] if v["kind"] == "SIP" and v["date"].startswith(m))
        if sip:
            break
    plan = {"budgets": sum(b["budget"] for b in r["budgets"]),
            "subscriptions": sum(p["amount"] / (12 if p["cycle"] == "yearly" else 1)
                                 for p in r["subscriptions"]),
            "emi": sum(e["amount"] for e in r["emis"] if e["months_left"] > 0),
            "sip": sip}
    r["plan"] = {**plan, "total": sum(plan.values())}
    return r


@app.get("/api/summary")
def summary(month: str = ""):
    try:
        start = date.fromisoformat((month or date.today().isoformat()[:7]) + "-01")
        end = date(start.year + start.month // 12, start.month % 12 + 1, 1)
    except ValueError:
        raise HTTPException(400, "month must be YYYY-MM")
    month = start.isoformat()[:7]
    charge_due()
    with Session() as s:
        emis = [{"id": e.id, "name": e.name, "amount": float(e.amount),
                 "next_due": e.next_due.isoformat(), "months_left": e.months_left}
                for e in s.scalars(select(Emi).order_by(Emi.next_due))]
        savings = [{"id": v.id, "date": v.date.isoformat(), "kind": v.kind, "name": v.name,
                    "amount": float(v.amount)}
                   for v in s.scalars(select(Saving).order_by(Saving.date.desc()))]
        plans = [{"id": p.id, "name": p.name, "amount": float(p.amount), "cycle": p.cycle,
                  "next_due": p.next_due.isoformat()}
                 for p in s.scalars(select(Subscription).order_by(Subscription.next_due))]
        trend = [{k: (v if k == "month" or v is None else float(v)) for k, v in r.items()}
                 for r in s.execute(TREND).mappings()]
        budgets = [{"category": r.category, "budget": float(r.budget), "spent": float(r.spent)}
                   for r in s.execute(BURN, {"start": start.isoformat(), "end": end.isoformat()})]
        rows = [{"id": t.id, "date": t.date.isoformat(), "description": t.description,
                 "amount": float(t.amount), "kind": t.kind, "category": t.category, "mode": t.mode}
                for t in s.scalars(select(Transaction).order_by(Transaction.date.desc()))]
    current = [r for r in rows if r["date"].startswith(month)]
    by_category = {}
    for r in current:
        if r["kind"] == "expense":
            by_category[r["category"]] = by_category.get(r["category"], 0) + r["amount"]
    this_month = date.today().isoformat()[:7]
    history = {int(t["month"][:4]) * 12 + int(t["month"][5:]) - 1: t["expense"]
               for t in trend if t["month"] < this_month and t["expense"] > 0}
    unusual = ml.anomalies([r for r in rows if r["kind"] == "expense"])
    alerts = [f"{b['category']} is over budget by ₹{b['spent'] - b['budget']:,.0f}"
              for b in budgets if b["spent"] > b["budget"]]
    alerts += [f"Unusual expense: {r['description']} (₹{r['amount']:,.0f})"
               for r in unusual if r["date"].startswith(month)]
    result = {"month": month, "subscriptions": plans, "emis": emis, "savings": savings,
            "total_saved": sum(v["amount"] for v in savings),
            "total_income": sum(t["income"] for t in trend),
            "total_expense": sum(t["expense"] for t in trend),
            "income": sum(r["amount"] for r in current if r["kind"] == "income"),
            "expense": sum(by_category.values()),
            "by_category": by_category, "budgets": budgets, "alerts": alerts,
            "trend": trend, "forecast": ml.forecast(history), "transactions": current}
    return with_savings(result)


def between(start, end):
    charge_due()
    query = select(Transaction).order_by(Transaction.date)
    if start:
        query = query.where(Transaction.date >= start)
    if end:
        query = query.where(Transaction.date <= end)
    with Session() as s:
        return list(s.scalars(query))


@app.get("/api/export")
def export(start: date | None = None, end: date | None = None):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["date", "description", "amount", "type", "category", "mode"])
    for t in between(start, end):
        d = t.description
        if d.startswith(("=", "+", "-", "@")):  # stop spreadsheet formulas
            d = "'" + d
        writer.writerow([t.date, d, t.amount, t.kind, t.category, t.mode])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=statement.csv"})


@app.get("/api/statement")
def statement(start: date, end: date):
    items = [t for t in between(start, end) if t.kind == "expense"]
    rows = "".join(f"<tr><td>{t.date}</td><td>{html.escape(t.description)}</td><td>{t.category}</td>"
                   f"<td>{t.mode}</td><td align=right>{t.amount:,.2f}</td></tr>" for t in items)
    with Session() as s:
        saved = list(s.scalars(select(Saving).where(Saving.date >= start, Saving.date <= end)
                               .order_by(Saving.date)))
    rows += "".join(f"<tr><td>{v.date}</td><td>{html.escape(v.name)}</td><td>Savings ({v.kind})</td>"
                    f"<td>Online</td><td align=right>{v.amount:,.2f}</td></tr>" for v in saved)
    total = sum(t.amount for t in items) + sum(v.amount for v in saved)
    cash = sum(t.amount for t in items if t.mode == "Cash")
    return HTMLResponse(f"""<!doctype html><meta charset="utf-8"><title>Expense statement</title>
<style>body{{font:14px system-ui;margin:32px}}table{{width:100%;border-collapse:collapse}}
td,th{{padding:6px;border-bottom:1px solid #ddd;text-align:left}}@media print{{button{{display:none}}}}</style>
<button onclick="print()">Print or save as PDF</button>
<h1>Expense statement</h1><p>{start} to {end}</p>
<p><b>Total ₹{total:,.2f}</b><br>Online ₹{total - cash:,.2f}<br>Cash ₹{cash:,.2f}</p>
<table><tr><th>Date</th><th>Description</th><th>Category</th><th>Mode</th><th>Amount (₹)</th></tr>{rows}</table>""")
