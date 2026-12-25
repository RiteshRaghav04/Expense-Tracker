# Smart Expense Manager
Tracks income and expenses, sets budgets, forecasts spending and flags unusual expenses.

## Run (simplest, uses SQLite)
    python -m venv venv
    source venv/bin/activate        # Windows: venv\Scripts\activate
    pip install -r requirements.txt
    uvicorn app.main:app --reload
Open http://localhost:8000. Import sample.csv to see demo data.

## Run with PostgreSQL
    docker compose up --build

## Tests and model scores
    python -m pytest
    python -m app.ml

## Notes
- There is no login, so anyone who has the URL can see and change the data. Don't put real data on a public deployment.
- sample.csv, the training examples and the evaluation data are made up. Scores don't show real-world accuracy.
- Rows with the same date, description, amount and type count as duplicates.
- Not included yet: login, Alembic migrations, stored predictions and alerts, EXPLAIN ANALYZE comparison.
