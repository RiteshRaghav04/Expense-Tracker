# Paisa Track

A personal finance web app that tracks income, expenses, subscriptions, EMIs, budgets and savings, and uses machine learning to categorize spending, forecast it and flag unusual expenses.

**Live demo:** https://expense-tracker-sww9.onrender.com (free hosting, so the first load can take about a minute)


## Features

- Add income and expenses, with Online or Cash payment mode
- Import bank data from CSV, with validation and duplicate removal
- Automatic category suggestion from the description
- Subscriptions and EMIs deducted on their due dates (applied when the app is opened)
- Monthly budgets with progress bars and over-budget alerts
- Savings tracker for SIP, FD, stocks and mutual funds
- Charts for income, expense, available balance and savings
- Next month's planned spending and a forecast from past months
- Unusual expense detection
- Expense statement (print or save as PDF) and CSV export

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python, FastAPI, Pydantic, Uvicorn |
| Database | PostgreSQL (Neon) in production, SQLite for local use |
| ORM | SQLAlchemy |
| Data and ML | Pandas, NumPy, scikit-learn |
| Frontend | HTML, CSS, JavaScript, Chart.js |
| Testing | Pytest |
| DevOps | Docker, Docker Compose, GitHub Actions |
| Hosting | Render |

## How it works

```
Manual entry or CSV upload
        ↓
Validate → remove duplicates → categorize
        ↓
Database (PostgreSQL / SQLite)
        ↓
SQL analytics + ML models
        ↓
FastAPI → dashboard, alerts, statements
```

## Machine learning

| Task | Method |
|---|---|
| Expense categorization | TF-IDF (character n-grams) + Logistic Regression |
| Spending forecast | Linear Regression, shown once there are 3 complete months (3-month average before that) |
| Unusual expenses | Isolation Forest, compared with the usual amount for that payee or category |

Run `python -m app.ml` to print category F1, forecast MAE and anomaly precision.

**Note:** the training examples, sample data and evaluation data are made up, so these scores don't show real-world accuracy.

## SQL highlights

- Window functions (`LAG`, rolling `AVG`) for monthly trends
- A common table expression (CTE) for budget usage
- Check and unique constraints, and an index on transaction date
- A CSV import with an invalid row saves nothing

## Run locally

```bash
git clone https://github.com/YOUR-USERNAME/pesa-track.git
cd pesa-track
python -m venv venv
venv\Scripts\activate          # macOS/Linux: source venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000, click **Start**, and import `sample.csv` from the Transactions tab.

With Docker and PostgreSQL:

```bash
docker compose up --build
```

## Deployment

1. Create a PostgreSQL database on Neon and copy its connection string.
2. Create a Web Service on Render from this repository, using Docker.
3. Add the environment variables below and deploy.

| Variable | Value |
|---|---|
| `DATABASE_URL` | Neon connection string (keep it secret) |
| `TZ` | `IST-5:30` |

## CSV format

```csv
date,description,amount,type,category,mode
2026-12-01,salary,30000,income,,Online
2026-12-05,grocery store,1200,expense,,Cash
```

`date`, `description` and `amount` are required. Categories are Food, Travel, Shopping, Bills and Other; leave it blank to auto-categorize.

## Tests

```bash
python -m pytest
```

GitHub Actions runs the tests on every push and pull request.

## Project structure

```
app/
  main.py      API routes and SQL analytics
  db.py        database models
  ml.py        machine learning
static/        index.html, style.css, app.js
tests/         automated tests
Dockerfile
docker-compose.yml
requirements.txt
sample.csv
```


