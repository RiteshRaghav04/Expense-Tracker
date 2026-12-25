from functools import lru_cache

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline

# Small made-up training set. Add your own labelled examples to improve it.
SEED = {
    "Food": "swiggy order|zomato dinner|grocery store|restaurant lunch|milk and bread|cafe coffee|vegetables market|pizza",
    "Travel": "uber ride|ola cab|metro recharge|petrol pump|train ticket|bus fare|flight booking|auto fare",
    "Shopping": "amazon order|flipkart purchase|new shoes|clothes mall|myntra shirt|electronics store|headphones|gift shop",
    "Bills": "electricity bill|mobile recharge|wifi broadband|house rent|water bill|gas cylinder|netflix subscription|insurance premium",
    "Other": "medicine pharmacy|doctor visit|movie tickets|gym fee|donation|salon haircut|school books|atm withdrawal",
}
CATEGORIES = list(SEED)


def _data():
    pairs = [(t, c) for c, texts in SEED.items() for t in texts.split("|")]
    return [p[0] for p in pairs], [p[1] for p in pairs]


def _pipeline():
    return make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)),
                         LogisticRegression(C=10, max_iter=1000))


@lru_cache
def _model():
    return _pipeline().fit(*_data())


def categorize(description):
    return str(_model().predict([description.lower()])[0])


def forecast(months):
    """months: {month_number: total} for complete months only."""
    if not months:
        return None
    x = sorted(months)
    y = [months[m] for m in x]
    average = float(np.mean(y[-3:]))
    linear = None
    if len(x) >= 3:
        model = LinearRegression().fit(np.array(x).reshape(-1, 1), y)
        today = pd.Timestamp.today()
        next_month = today.year * 12 + today.month  # zero-based month + 1
        linear = max(0.0, float(model.predict([[next_month]])[0]))
    return {"average_3_month": round(average, 2),
            "linear": None if linear is None else round(linear, 2)}


def anomalies(rows):
    """Unusually large expenses compared with others in the same category."""
    if len(rows) < 10:
        return []
    df = pd.DataFrame(rows)
    usual = df.groupby("category").amount.transform("median")
    if "description" in df:
        same = df.groupby(df.description.str.split(" (", regex=False).str[0].str.lower()).amount
        usual = usual.where(same.transform("size") < 3, same.transform("median"))
    ratio = df.amount / usual
    features = np.log(ratio).to_frame()
    flags = IsolationForest(random_state=42).fit_predict(features)
    return df[(flags == -1) & (ratio > 2)].to_dict("records")


def evaluate():
    texts, labels = _data()
    folds = StratifiedKFold(4, shuffle=True, random_state=42)
    predicted = cross_val_predict(_pipeline(), texts, labels, cv=folds)
    print("Category macro F1:", round(f1_score(labels, predicted, average="macro"), 3))

    # Synthetic monthly spending, to compare the two forecasts
    y = 12000 + 300 * np.arange(12) + np.random.default_rng(1).normal(0, 800, 12)
    lin, avg = [], []
    for i in range(3, 12):
        fit = LinearRegression().fit(np.arange(i).reshape(-1, 1), y[:i])
        lin.append(abs(fit.predict([[i]])[0] - y[i]))
        avg.append(abs(y[i - 3:i].mean() - y[i]))
    print("Forecast MAE, linear:", round(np.mean(lin)), "3-month average:", round(np.mean(avg)))

    rows = [{"id": i, "category": "Food", "amount": 200 + i * 5} for i in range(30)]
    rows += [{"id": 100, "category": "Food", "amount": 5000},
             {"id": 101, "category": "Food", "amount": 8000}]
    found = [r["id"] for r in anomalies(rows)]
    precision = sum(i >= 100 for i in found) / len(found) if found else 0
    print("Anomaly precision (synthetic):", round(precision, 3))


if __name__ == "__main__":
    evaluate()
