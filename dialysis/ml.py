"""Lab 13 (SVC classification) and Lab 14 (Random Forest regression).

ALL TRAINING DATA IS SYNTHETIC. The labels and minutes are produced by
invented formulas, so the models mostly re-learn those formulas. The scores
say NOTHING about real patients, roads or accuracy in the real world.

Models are trained when the program starts (about a second, fixed random
seeds, no internet). They are not saved with pickle: loading a pickle file
from an untrusted source can run code, and retraining is cheap.
"""
import random
from functools import lru_cache

import pandas as pd
from sklearn import svm
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import (accuracy_score, confusion_matrix, mean_absolute_error,
                             mean_squared_error, precision_score, r2_score,
                             recall_score)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, OneHotEncoder

SPEED = {"car": 40, "rickshaw": 25, "tractor": 18}   # km/h, used to INVENT data
FEATURES = ["vehicle", "road_risk", "phone", "distance"]
CATS = {"vehicle": list(SPEED), "road_risk": ["low", "high"],
        "phone": ["yes", "no"], "distance": ["near", "far"]}


# ------------------------------------------------ Lab 13: classification ----

def follow_up_data(n=400, seed=1):
    """Synthetic rows. Label = a scoring rule plus 8% random flips (noise)."""
    rng, rows = random.Random(seed), []
    for _ in range(n):
        row = {k: rng.choice(v) for k, v in CATS.items()}
        score = ((row["road_risk"] == "high") * 2 + (row["phone"] == "no") * 2
                 + (row["distance"] == "far") + (row["vehicle"] == "rickshaw"))
        label = score >= 3
        if rng.random() < 0.08:
            label = not label
        row["follow_up"] = "Yes" if label else "No"
        rows.append(row)
    return pd.DataFrame(rows)


def train_classifier():
    """SVC predicting 'follow-up call: Yes/No'. Returns (model, label_encoder, report).

    LabelEncoder turns the TARGET words into numbers (No=0, Yes=1, sorted order).
    The four input columns use OneHotEncoder instead: label-encoding "vehicle"
    would invent an order (car < rickshaw < tractor) that SVC's distance-based
    kernel would then treat as real.
    """
    df = follow_up_data()
    labels = LabelEncoder().fit(["No", "Yes"])
    X, y = df[FEATURES], labels.transform(df["follow_up"])
    X_tr, X_te, y_tr, y_te = train_test_split(
        X, y, test_size=0.2, random_state=0, stratify=y)       # test rows unseen
    prep = ColumnTransformer(
        [("onehot", OneHotEncoder(handle_unknown="ignore"), FEATURES)])
    model = Pipeline([("prep", prep), ("svc", svm.SVC())]).fit(X_tr, y_tr)
    pred = model.predict(X_te)
    report = dict(accuracy=accuracy_score(y_te, pred),
                  precision=precision_score(y_te, pred, pos_label=1),
                  recall=recall_score(y_te, pred, pos_label=1),
                  matrix=confusion_matrix(y_te, pred).tolist(),   # rows: actual No, Yes
                  test_rows=len(y_te))
    return model, labels, report


def predict_follow_up(model, labels, row):
    """row: dict with vehicle, road_risk, phone, distance. Returns 'Yes' or 'No'."""
    X = pd.DataFrame([{k: row[k] for k in FEATURES}])
    return str(labels.inverse_transform(model.predict(X))[0])


# --------------------------------------------------- Lab 14: regression ----

def travel_data(n=600, seed=2, speeds=None):
    """Synthetic trips. minutes = distance / speed, slowed by water and rain.

    speeds: typical km/h per vehicle. The default values are INVENTED; a region file
    can give its own ("speeds_kmh") so that planned travel times reflect local roads.
    """
    speeds = speeds or SPEED
    rng, rows = random.Random(seed), []
    for _ in range(n):
        v = rng.choice(list(speeds))
        km, water, rain = rng.uniform(1, 15), rng.uniform(0, 60), rng.uniform(0, 80)
        slow = 1 + water / (200 if v == "tractor" else 50) + rain / 200
        minutes = km / speeds[v] * 60 * slow * rng.uniform(0.92, 1.08)
        rows.append(dict(km=km, water_cm=water, rain_mm=rain,
                         vehicle=v, minutes=minutes))
    return pd.DataFrame(rows)


def train_regressor(speeds=None):
    """Random Forest predicting minutes for one road. Returns (model, report)."""
    df = travel_data(speeds=speeds)
    X, y = df.drop(columns="minutes"), df["minutes"]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.3, random_state=42)
    prep = ColumnTransformer(
        [("vehicle", OneHotEncoder(handle_unknown="ignore"), ["vehicle"])],
        remainder="passthrough")
    model = Pipeline([("prep", prep), ("rf", RandomForestRegressor(
        n_estimators=100, random_state=42))]).fit(X_tr, y_tr)
    pred = model.predict(X_te)
    report = dict(MAE=mean_absolute_error(y_te, pred),
                  RMSE=mean_squared_error(y_te, pred) ** 0.5,
                  R2=r2_score(y_te, pred), test_rows=len(y_te))
    return model, report


def get_models(speeds=None):
    """Train both models once per program run (and per speed table) and reuse them."""
    return _models(tuple(sorted(speeds.items())) if speeds else None)


@lru_cache(maxsize=4)
def _models(speeds_key):
    clf, labels, clf_report = train_classifier()
    reg, reg_report = train_regressor(dict(speeds_key) if speeds_key else None)
    return dict(classifier=clf, labels=labels, classifier_report=clf_report,
                regressor=reg, regressor_report=reg_report)


def predict_follow_up_detail(model, labels, row):
    """Follow-up flag WITH its uncertainty, for display.

    Returns {flag, margin, confidence, advisory}. The SVC margin is how far
    the case sits from the decision boundary: near zero the model is unsure.
    It is NOT a probability and NOT a clinical risk score. Advisory only:
    this flag may prompt a phone call, it never overrides safety rules and
    never decides who is treated.
    """
    X = pd.DataFrame([{k: row[k] for k in FEATURES}])
    flag = str(labels.inverse_transform(model.predict(X))[0])
    try:
        margin = float(model.decision_function(X)[0])
    except Exception:
        margin = 0.0
    # decision_function sign follows the positive class (Yes=1 in label order)
    strength = abs(margin)
    confidence = "clearer" if strength >= 1.0 else "borderline" if strength >= 0.35 else "uncertain"
    return dict(flag=flag, margin=round(margin, 3), confidence=confidence,
                advisory=("Advisory only: synthetic-data demo model. It may prompt a "
                          "follow-up call; it never overrides safety rules and never "
                          "decides who is treated."))
