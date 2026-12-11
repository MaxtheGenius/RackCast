"""Viability model: how suitable each municipality is for a data center.

The score combines two complementary views:

1. **Suitability** (explainable, expert-weighted). Every indicator is turned
   into a 0-100 score by ranking the 8,132 municipalities against each
   other (100 = best in Spain), in the direction that favours a data center
   (closer to the 400 kV grid, cooler, less water stress, lower seismic
   hazard, and so on). The indicators of each domain are averaged with the
   weights in ``models/features.py``, and the eight domain scores with
   ``DOMAIN_WEIGHTS``. An indicator a municipality lacks is left out of its
   domain average; a domain with no indicator at all gets the neutral 50.
2. **Market fit** (learned). A classifier learns what the municipalities
   that already host a data center (PeeringDB facilities) have in common,
   from territorial indicators only: the indicators built from PeeringDB
   itself are left out, so the model cannot simply recognise the answer.
   Only 34 municipalities host one and the others are not true negatives (a
   site may be suitable but still unbuilt), so the model ranks rather than
   classifies. Two candidates compete: LightGBM (gradient-boosted trees) and
   an L1-penalized (sparse) logistic regression. Both are validated with
   cross-validation grouped by province, so every municipality is scored by
   a model that never saw its province, repeated with five seeds; the one
   with the better average precision (the metric that matters when
   positives are rare) is kept. Both are compared with two baselines:
   ranking by population and by the suitability score. The market-fit score
   is the percentile of the kept model's probability; its exact SHAP values
   (TreeSHAP for LightGBM, coefficient times standardized value for the
   logistic regression) say which indicators push each municipality up or
   down.

``viability_score = SUITABILITY_WEIGHT × suitability + MARKET_WEIGHT × market fit``.

Outputs:
    ``data/processed/fact_viability_score.parquet`` (one row per municipality)
    ``data/processed/fact_viability_drivers.parquet`` (SHAP value per feature)
    ``models/artifacts/``: the model, its metrics, the feature importance and
    the cross-validated predictions.
Both tables are also replaced in the Data Warehouse.

Usage:
    python -m models.viability
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

from etl.config import PROCESSED_DIR, RAW_DIR, ROOT_DIR, WAREHOUSE_PATH
from etl.extract_telecom import facilities
from etl.geo import PreparedPolygons
from etl.utils import get_logger, write_parquet
from models.features import (
    DOMAIN_OF,
    DOMAINS,
    INDEX_FEATURES,
    MODEL_FEATURES,
    load_feature_table,
    save_features,
)

logger = get_logger("viability")

MODEL_VERSION = "viability-1.0"

# Weight of each domain in the suitability score (they add up to 100). Power
# and connectivity decide where a data center can operate at all; water,
# climate, land and risks shape its cost and resilience; the socioeconomic
# context and the environmental constraints complete the picture.
DOMAIN_WEIGHTS = {
    "energy": 25,
    "connectivity": 20,
    "water": 12,
    "climate": 10,
    "land": 10,
    "risk": 10,
    "socioeconomic": 8,
    "environmental": 5,
}
SUITABILITY_WEIGHT = 0.7
MARKET_WEIGHT = 0.3
NEUTRAL_SCORE = 50.0

# Two candidate models compete for the market-fit score; the one with the
# better cross-validated average precision is kept.
#
# LightGBM: shallow trees and subsampling, because there are few positive
# examples; positives weigh more so that the trees split on them.
LIGHTGBM_PARAMS = {
    "objective": "binary",
    "n_estimators": 300,
    "learning_rate": 0.03,
    "num_leaves": 8,
    "max_depth": 4,
    "min_child_samples": 10,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "scale_pos_weight": 5.0,
    "random_state": 42,
    "verbose": -1,
}
# Sparse logistic regression: an L1 penalty keeps only the indicators that
# matter, which suits 34 positive examples better than many free parameters.
LOGISTIC_C = 0.1
SKEWNESS_FOR_LOG = 2.0
CV_FOLDS = 5
# The splits are repeated with several seeds, because with so few positives
# one split alone gives noisy metrics.
CV_SEEDS = (1, 2, 3, 4, 5)
TOP_SHARES = (0.01, 0.05)

RAW_FACILITIES_PATH = RAW_DIR / "peeringdb" / "fac.json"
GEOJSON_PATH = PROCESSED_DIR / "municipalities.geojson"
SCORE_OUTPUT_PATH = PROCESSED_DIR / "fact_viability_score.parquet"
DRIVERS_OUTPUT_PATH = PROCESSED_DIR / "fact_viability_drivers.parquet"
ARTIFACTS_DIR = ROOT_DIR / "models" / "artifacts"

# Validation.
MIN_POSITIVE_MUNICIPALITIES = 25
MIN_CV_ROC_AUC = 0.75
TOP_SHARE_FOR_HUBS = 0.05  # Madrid and Barcelona must be in the top 5 %
HUB_CODES = {"28079": "Madrid", "08019": "Barcelona"}


# --------------------------------------------------------------------------
# Labels
# --------------------------------------------------------------------------


def data_center_counts(fac: list[dict], municipalities: dict) -> pd.Series:
    """Number of PeeringDB facilities in each municipality (only those with any)."""
    sites = facilities(fac)
    boundaries = PreparedPolygons(municipalities["features"])
    owners = boundaries.covering(sites["longitude"].to_numpy(), sites["latitude"].to_numpy())
    codes = pd.Series([boundaries.ids[owner] for owner in owners if owner >= 0], dtype="object")
    outside = int((owners < 0).sum())
    if outside:
        logger.warning("%d data centers fall outside every municipality and are left out", outside)
    return codes.value_counts().rename("data_centers")


def load_counts(fac_path: Path = RAW_FACILITIES_PATH, geojson_path: Path = GEOJSON_PATH) -> pd.Series:
    """Data centers per municipality: the PeeringDB facilities located inside each municipal boundary."""
    for path in (fac_path, geojson_path):
        if not path.exists():
            raise FileNotFoundError(f"{path} not found. Run python -m etl.run_pipeline first.")
    fac = json.loads(fac_path.read_text(encoding="utf-8"))
    municipalities = json.loads(geojson_path.read_text(encoding="utf-8"))
    return data_center_counts(fac.get("data", fac), municipalities)


# --------------------------------------------------------------------------
# Suitability
# --------------------------------------------------------------------------


def indicator_score(values: pd.Series, higher_is_better: bool) -> pd.Series:
    """0-100 score of one indicator: its rank among all municipalities.

    Ties share the average rank. A yes/no indicator scores 0 or 100.
    Missing values stay missing.
    """
    present = values.dropna()
    if present.nunique() <= 1:
        score = pd.Series(NEUTRAL_SCORE, index=present.index)
    elif present.nunique() == 2:
        score = 100 * (present == present.max()).astype(float)
    else:
        ranks = present.rank(method="average")
        score = 100 * (ranks - ranks.min()) / (ranks.max() - ranks.min())
    if not higher_is_better:
        score = 100 - score
    return score.reindex(values.index)


def domain_scores(features: pd.DataFrame) -> pd.DataFrame:
    """Score of every domain (0-100) for every municipality."""
    scores = pd.DataFrame(index=features.index)
    for domain in DOMAINS:
        members = [feature for feature in INDEX_FEATURES if feature.domain == domain]
        weighted = pd.Series(0.0, index=features.index)
        weights = pd.Series(0.0, index=features.index)
        for feature in members:
            score = indicator_score(features[feature.name], bool(feature.higher_is_better))
            present = score.notna()
            weighted += score.fillna(0) * feature.index_weight
            weights += present * feature.index_weight
        scores[f"{domain}_score"] = (weighted / weights.where(weights > 0)).fillna(NEUTRAL_SCORE).round(2)
    return scores


def suitability_score(scores: pd.DataFrame) -> pd.Series:
    """The weighted mean of the domain scores (``DOMAIN_WEIGHTS``), rounded to two decimals."""
    total = sum(DOMAIN_WEIGHTS.values())
    weighted = sum(scores[f"{domain}_score"] * weight for domain, weight in DOMAIN_WEIGHTS.items())
    return (weighted / total).round(2)


# --------------------------------------------------------------------------
# Market fit
# --------------------------------------------------------------------------


def make_lightgbm(params: dict | None = None):
    """A LightGBM classifier with the given parameters (``LIGHTGBM_PARAMS`` by default)."""
    from lightgbm import LGBMClassifier

    return LGBMClassifier(**(params or LIGHTGBM_PARAMS))


def l1_logistic_regression(c: float):
    """A lasso (L1) logistic regression with the liblinear solver, on every supported scikit-learn.

    scikit-learn 1.8 selects the L1 penalty with ``l1_ratio=1.0`` and
    deprecates ``penalty``; earlier versions (the last ones for Python
    3.10) ignore ``l1_ratio`` unless the penalty is elastic net, and would
    silently fit a dense L2 model instead.
    """
    import sklearn
    from sklearn.linear_model import LogisticRegression

    major, minor = (int(part) for part in sklearn.__version__.split(".")[:2])
    if (major, minor) >= (1, 8):
        return LogisticRegression(C=c, l1_ratio=1.0, solver="liblinear", max_iter=5000)
    return LogisticRegression(C=c, penalty="l1", solver="liblinear", max_iter=5000)


class SparseLogisticModel:
    """L1-penalized logistic regression on standardized indicators.

    Skewed indicators (counts, distances, population) are log-transformed and
    missing values take the training median; every indicator is then
    standardized. ``predict(x, pred_contrib=True)`` returns the exact SHAP
    values of this linear model, the coefficient times the standardized
    value (whose training mean is zero), plus the intercept as the base value,
    in the same layout as LightGBM.
    """

    def __init__(self, c: float = LOGISTIC_C) -> None:
        self.c = c

    def fit(self, x: pd.DataFrame, y: np.ndarray) -> SparseLogisticModel:
        """Learn the log transforms, medians and standardization, then fit the L1 logistic regression."""
        self.columns = list(x.columns)
        self.log_columns = [
            column for column in self.columns if x[column].min() >= 0 and x[column].skew() > SKEWNESS_FOR_LOG
        ]
        transformed = self._log(x)
        self.medians = transformed.median()
        filled = transformed.fillna(self.medians)
        self.means = filled.mean()
        self.scales = filled.std().replace(0, 1).fillna(1)
        self.model = l1_logistic_regression(self.c)
        self.model.fit(self._standardize(x), y)
        return self

    def _log(self, x: pd.DataFrame) -> pd.DataFrame:
        transformed = x[self.columns].astype(float).copy()
        transformed[self.log_columns] = np.log1p(transformed[self.log_columns].clip(lower=0))
        return transformed

    def _standardize(self, x: pd.DataFrame) -> pd.DataFrame:
        return (self._log(x).fillna(self.medians) - self.means) / self.scales

    def predict_proba(self, x: pd.DataFrame) -> np.ndarray:
        """Probabilities of hosting no data center and of hosting one."""
        return self.model.predict_proba(self._standardize(x))

    def predict(self, x: pd.DataFrame, pred_contrib: bool = False) -> np.ndarray:
        """Predicted classes or, with ``pred_contrib``, each feature's contribution to the log-odds
        followed by the intercept (the layout LightGBM uses).
        """
        if not pred_contrib:
            return self.model.predict(self._standardize(x))
        contributions = self._standardize(x).to_numpy() * self.model.coef_[0]
        return np.column_stack([contributions, np.full(len(x), self.model.intercept_[0])])


MODEL_FACTORIES = {"lightgbm": make_lightgbm, "sparse_logistic": SparseLogisticModel}


def cross_validated_probabilities(
    x: pd.DataFrame,
    y: np.ndarray,
    groups: np.ndarray,
    model_factory=make_lightgbm,
    folds: int = CV_FOLDS,
    seed: int = CV_SEEDS[0],
) -> tuple[np.ndarray, list[dict]]:
    """Out-of-fold probabilities, grouped by province and stratified by label.

    Every municipality is scored by a model trained on other provinces only.
    Returns the probabilities and one record per fold.
    """
    splitter = StratifiedGroupKFold(n_splits=folds, shuffle=True, random_state=seed)
    probabilities = np.full(len(y), np.nan)
    records = []
    for fold, (train, test) in enumerate(splitter.split(x, y, groups), start=1):
        model = model_factory()
        model.fit(x.iloc[train], y[train])
        probabilities[test] = model.predict_proba(x.iloc[test])[:, 1]
        record = {
            "fold": fold,
            "municipalities": len(test),
            "positives": int(y[test].sum()),
            "provinces": len(np.unique(groups[test])),
        }
        if 0 < y[test].sum() < len(test):
            record["roc_auc"] = round(float(roc_auc_score(y[test], probabilities[test])), 4)
        records.append(record)
    return probabilities, records


def ranking_metrics(y: np.ndarray, scores: np.ndarray) -> dict:
    """How well a score ranks the municipalities that host a data center."""
    order = np.argsort(-scores, kind="stable")
    metrics = {
        "roc_auc": round(float(roc_auc_score(y, scores)), 4),
        "average_precision": round(float(average_precision_score(y, scores)), 4),
    }
    for share in TOP_SHARES:
        top = max(1, round(share * len(y)))
        metrics[f"recall_top_{int(share * 100)}pct"] = round(float(y[order[:top]].sum() / y.sum()), 4)
    return metrics


def shap_values(model, x: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    """Exact TreeSHAP contributions to the log-odds, and the base value."""
    contributions = model.predict(x, pred_contrib=True)
    return pd.DataFrame(contributions[:, :-1], columns=x.columns, index=x.index), contributions[:, -1]


def percentile_score(values: pd.Series) -> pd.Series:
    """0-100 by rank: 100 for the highest value."""
    ranks = values.rank(method="average")
    return (100 * (ranks - ranks.min()) / (ranks.max() - ranks.min())).round(2)


# --------------------------------------------------------------------------
# Transform, validate and load
# --------------------------------------------------------------------------


def evaluate_candidates(
    x: pd.DataFrame, y: np.ndarray, groups: np.ndarray, candidates: dict
) -> tuple[dict, dict, dict]:
    """Repeated grouped cross-validation of every candidate model.

    Returns the mean metrics of each candidate over the seeds, and the
    out-of-fold probabilities and fold records of the first seed.
    """
    evaluation, probabilities, folds = {}, {}, {}
    for name, factory in candidates.items():
        runs = []
        for seed in CV_SEEDS:
            oof, records = cross_validated_probabilities(x, y, groups, model_factory=factory, seed=seed)
            runs.append(ranking_metrics(y, oof))
            if seed == CV_SEEDS[0]:
                probabilities[name], folds[name] = oof, records
        evaluation[name] = {key: round(float(np.mean([run[key] for run in runs])), 4) for key in runs[0]}
        evaluation[name]["average_precision_sd"] = round(float(np.std([run["average_precision"] for run in runs])), 4)
        logger.info(
            "Candidate %s: cross-validated ROC AUC %.3f, average precision %.3f",
            name,
            evaluation[name]["roc_auc"],
            evaluation[name]["average_precision"],
        )
    return evaluation, probabilities, folds


def score(
    features: pd.DataFrame,
    counts: pd.Series,
    scored_at: pd.Timestamp | None = None,
    candidates: dict | None = None,
):
    """Score every municipality; returns the score table, drivers and a report."""
    candidates = candidates or MODEL_FACTORIES
    features = features.reset_index(drop=True)
    data_centers = features["municipality_code"].map(counts).fillna(0).astype(int)
    y = (data_centers > 0).to_numpy().astype(int)
    x = features[MODEL_FEATURES]
    groups = features["province_code"].to_numpy()

    domains = domain_scores(features)
    suitability = suitability_score(domains)

    logger.info(
        "Training on %d municipalities, %d with a data center, %d features",
        len(y),
        int(y.sum()),
        len(MODEL_FEATURES),
    )
    evaluation, probabilities, folds = evaluate_candidates(x, y, groups, candidates)
    selected = max(evaluation, key=lambda name: evaluation[name]["average_precision"])
    oof = probabilities[selected]
    model = candidates[selected]()
    model.fit(x, y)
    probability = pd.Series(model.predict_proba(x)[:, 1], index=features.index)
    contributions, base_value = shap_values(model, x)

    market_fit = percentile_score(probability)
    viability = (SUITABILITY_WEIGHT * suitability + MARKET_WEIGHT * market_fit).round(2)
    scored_at = scored_at or pd.Timestamp.now().floor("s")

    table = pd.concat(
        [
            pd.DataFrame(
                {
                    "municipality_code": features["municipality_code"],
                    "model_version": MODEL_VERSION,
                    "scored_at": scored_at,
                    "viability_score": viability,
                    "viability_rank": viability.rank(method="min", ascending=False).astype(int),
                    "suitability_score": suitability,
                    "market_fit_score": market_fit,
                    "market_probability": probability.round(6),
                }
            ),
            domains,
            pd.DataFrame({"data_centers": data_centers}),
        ],
        axis=1,
    )

    drivers = contributions.reset_index(names="row").melt(id_vars="row", var_name="feature", value_name="shap_value")
    drivers["municipality_code"] = features["municipality_code"].to_numpy()[drivers["row"]]
    drivers["feature_value"] = x.to_numpy()[drivers["row"].to_numpy(), [x.columns.get_loc(f) for f in drivers["feature"]]]
    drivers["domain"] = drivers["feature"].map(DOMAIN_OF)
    drivers["model_version"] = MODEL_VERSION
    drivers["shap_value"] = drivers["shap_value"].round(6)
    drivers = drivers[["municipality_code", "model_version", "feature", "domain", "feature_value", "shap_value"]]

    importance = (
        contributions.abs()
        .mean()
        .rename_axis("feature")
        .rename("mean_abs_shap")
        .reset_index()
        .assign(domain=lambda frame: frame["feature"].map(DOMAIN_OF))
        .sort_values("mean_abs_shap", ascending=False, ignore_index=True)
    )
    domain_importance = importance.groupby("domain")["mean_abs_shap"].sum()
    report = {
        "model_version": MODEL_VERSION,
        "scored_at": str(scored_at),
        "municipalities": len(y),
        "positive_municipalities": int(y.sum()),
        "data_centers": int(data_centers.sum()),
        "features": MODEL_FEATURES,
        "selected_model": selected,
        "lightgbm_params": LIGHTGBM_PARAMS,
        "logistic_c": LOGISTIC_C,
        "domain_weights": DOMAIN_WEIGHTS,
        "blend": {"suitability": SUITABILITY_WEIGHT, "market_fit": MARKET_WEIGHT},
        "cross_validation": {
            "method": f"StratifiedGroupKFold by province, {CV_FOLDS} folds, repeated with seeds {list(CV_SEEDS)}",
            "candidates": evaluation,
            "model": evaluation[selected],
            "folds": folds[selected],
            "baseline_population": ranking_metrics(y, features["population"].fillna(0).to_numpy()),
            "baseline_suitability": ranking_metrics(y, suitability.to_numpy()),
        },
        "shap_additivity_max_error": float(
            np.abs(contributions.sum(axis=1).to_numpy() + base_value - _log_odds(probability.to_numpy())).max()
        ),
        "domain_importance_pct": (100 * domain_importance / domain_importance.sum()).round(1).to_dict(),
    }
    return table, drivers, importance, oof, model, report


def _log_odds(probability: np.ndarray) -> np.ndarray:
    clipped = np.clip(probability, 1e-15, 1 - 1e-15)
    return np.log(clipped / (1 - clipped))


def validate(table: pd.DataFrame, report: dict) -> None:
    """Raise ``ValueError`` unless the scores are complete and the model is credible.

    Every score must lie within 0-100, enough municipalities must host a data center, the
    cross-validated ROC AUC must reach ``MIN_CV_ROC_AUC``, the SHAP values must add up to the
    model output, and the main hubs (``HUB_CODES``) must rank in the top ``TOP_SHARE_FOR_HUBS``.
    """
    errors = []
    if table["viability_score"].isna().any() or not table["viability_score"].between(0, 100).all():
        errors.append("viability scores missing or outside 0-100")
    if report["positive_municipalities"] < MIN_POSITIVE_MUNICIPALITIES:
        errors.append(f"only {report['positive_municipalities']} municipalities with a data center")
    roc_auc = report["cross_validation"]["model"]["roc_auc"]
    if roc_auc < MIN_CV_ROC_AUC:
        errors.append(f"cross-validated ROC AUC {roc_auc} below {MIN_CV_ROC_AUC}")
    if report["shap_additivity_max_error"] > 1e-3:
        errors.append(f"SHAP values do not add up to the model output ({report['shap_additivity_max_error']:.2e})")
    top = TOP_SHARE_FOR_HUBS * len(table)
    ranks = table.set_index("municipality_code")["viability_rank"]
    for code, name in HUB_CODES.items():
        if code in ranks.index and ranks[code] > top:
            errors.append(f"{name} ranks {ranks[code]}, outside the top {int(TOP_SHARE_FOR_HUBS * 100)} %")
    if errors:
        raise ValueError("Viability validation failed: " + "; ".join(errors))

    cv = report["cross_validation"]
    logger.info(
        "Validation passed: selected %s, cross-validated ROC AUC %.3f (population %.3f, suitability %.3f), "
        "average precision %.3f (population %.3f), %.0f %% of data center municipalities in the top 5 %%",
        report["selected_model"],
        cv["model"]["roc_auc"],
        cv["baseline_population"]["roc_auc"],
        cv["baseline_suitability"]["roc_auc"],
        cv["model"]["average_precision"],
        cv["baseline_population"]["average_precision"],
        100 * cv["model"]["recall_top_5pct"],
    )


def save_artifacts(model, importance: pd.DataFrame, oof: np.ndarray, table: pd.DataFrame, report: dict) -> None:
    """Write the model (LightGBM booster or logistic coefficients), its metrics, the feature importance
    and the out-of-fold predictions to ``models/artifacts``.
    """
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    for stale in ARTIFACTS_DIR.glob("viability_model.*"):
        stale.unlink()
    if hasattr(model, "booster_"):
        model.booster_.save_model(str(ARTIFACTS_DIR / "viability_model.txt"))
    else:
        pd.DataFrame(
            {
                "feature": model.columns,
                "coefficient": model.model.coef_[0],
                "log_transformed": [column in model.log_columns for column in model.columns],
                "median": model.medians.to_numpy(),
                "mean": model.means.to_numpy(),
                "scale": model.scales.to_numpy(),
            }
        ).to_csv(ARTIFACTS_DIR / "viability_model.csv", index=False)
    (ARTIFACTS_DIR / "viability_metrics.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    importance.to_csv(ARTIFACTS_DIR / "feature_importance.csv", index=False)
    pd.DataFrame(
        {
            "municipality_code": table["municipality_code"],
            "data_centers": table["data_centers"],
            "cv_probability": np.round(oof, 6),
        }
    ).to_csv(ARTIFACTS_DIR / "cv_predictions.csv", index=False)
    logger.info("Saved the model and its metrics to %s", ARTIFACTS_DIR)


def load_into_warehouse(table: pd.DataFrame, drivers: pd.DataFrame, warehouse_path: Path = WAREHOUSE_PATH) -> None:
    """Replace this model version's rows in the warehouse tables."""
    import duckdb

    from warehouse.build_warehouse import load_fact_table

    with duckdb.connect(str(warehouse_path)) as connection:
        for name, frame in (("fact_viability_drivers", drivers), ("fact_viability_score", table)):
            connection.execute(f"DELETE FROM {name} WHERE model_version = ?", [MODEL_VERSION])
            load_fact_table(connection, name, frame, source=name)


def run(warehouse_path: Path = WAREHOUSE_PATH) -> pd.DataFrame:
    """Score every municipality and store the result.

    Loads the indicators from the warehouse, trains and selects the market-fit model, validates the
    scores, writes them with their SHAP drivers to the processed zone and the warehouse, and logs the
    most viable municipalities. Returns the score table.
    """
    features = load_feature_table(warehouse_path)
    save_features(features)
    table, drivers, importance, oof, model, report = score(features, load_counts())
    validate(table, report)
    write_parquet(table, SCORE_OUTPUT_PATH)
    write_parquet(drivers, DRIVERS_OUTPUT_PATH)
    save_artifacts(model, importance, oof, table, report)
    load_into_warehouse(table, drivers, warehouse_path)
    best = table.nsmallest(5, "viability_rank").merge(features[["municipality_code", "municipality_name"]])
    logger.info(
        "Most viable: %s",
        ", ".join(f"{row.municipality_name} ({row.viability_score:.1f})" for row in best.itertuples()),
    )
    return table


if __name__ == "__main__":
    run()
