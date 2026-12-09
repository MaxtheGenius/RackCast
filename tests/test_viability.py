"""Tests for the feature table and the viability model."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression

from models import features as feature_table
from models import viability
from models.features import DOMAINS, FEATURE_NAMES, FEATURES, ID_COLUMNS, MODEL_FEATURES

# --------------------------------------------------------------------------
# Feature catalogue and table
# --------------------------------------------------------------------------


def test_feature_catalogue_is_consistent() -> None:
    assert len(FEATURE_NAMES) == len(set(FEATURE_NAMES))
    assert set(viability.DOMAIN_WEIGHTS) == set(DOMAINS)
    assert sum(viability.DOMAIN_WEIGHTS.values()) == 100
    for domain in DOMAINS:
        weights = [feature.index_weight for feature in FEATURES if feature.domain == domain]
        assert sum(weights) == pytest.approx(1.0), domain
    for feature in FEATURES:
        # A scored indicator needs a direction.
        assert feature.index_weight == 0 or feature.higher_is_better is not None, feature.name


def test_model_leaves_out_the_indicators_built_from_peeringdb() -> None:
    assert "nearest_ixp_km" not in MODEL_FEATURES
    assert "data_centers_50km" not in MODEL_FEATURES
    assert "nearest_ixp_km" in [feature.name for feature in viability.INDEX_FEATURES]


def _profiles(rows: int = 3) -> pd.DataFrame:
    profiles = pd.DataFrame({name: np.arange(rows, dtype=float) + 1 for name in FEATURE_NAMES})
    profiles = profiles.drop(columns=["population_density_km2"])
    profiles["municipality_code"] = [f"28{index:03d}" for index in range(rows)]
    profiles["municipality_name"] = [f"Town {index}" for index in range(rows)]
    profiles["province_code"] = "28"
    profiles["region_code"] = "13"
    profiles["latitude"] = 40.4
    profiles["longitude"] = -3.7
    profiles["area_km2"] = [10.0, 0.0, 20.0][:rows]
    profiles["population"] = [1000.0, 50.0, 4000.0][:rows]
    profiles["aquifer_overexploited"] = pd.Series([True, None, False][:rows], dtype=object)
    profiles["companies"] = [80.0, 2.0, 300.0][:rows]
    return profiles


def test_build_features_derives_density_and_converts_booleans() -> None:
    table = feature_table.build_features(_profiles())
    assert list(table.columns) == ID_COLUMNS + FEATURE_NAMES
    assert table["population_density_km2"].tolist()[0] == 100.0
    assert np.isnan(table["population_density_km2"].tolist()[1])  # no area
    assert table["aquifer_overexploited"].tolist()[0] == 1.0
    assert np.isnan(table["aquifer_overexploited"].tolist()[1])
    assert all(table[name].dtype == float for name in FEATURE_NAMES)


def test_hidden_ict_companies_are_estimated_from_total_companies() -> None:
    frame = pd.DataFrame(
        {
            "population": [6000.0, 9000.0, 800.0, 150.0, 50000.0],
            "companies": [400.0, 600.0, 50.0, np.nan, 4000.0],
            "ict_companies": [8.0, 12.0, np.nan, np.nan, 160.0],
        }
    )
    # Reference share: (8 + 12) / (400 + 600) = 2 %; the large town is not in the band.
    assert feature_table.estimate_ict_companies(frame).tolist() == [8.0, 12.0, 1.0, 0.0, 160.0]


def test_missing_summary_sorts_by_missing_share() -> None:
    table = feature_table.build_features(_profiles())
    summary = feature_table.missing_summary(table)
    assert summary.iloc[0]["missing_pct"] == pytest.approx(100 / 3, abs=0.01)
    assert set(summary["domain"]) == set(DOMAINS)


# --------------------------------------------------------------------------
# Suitability
# --------------------------------------------------------------------------


def test_indicator_score_ranks_in_the_right_direction() -> None:
    values = pd.Series([10.0, 30.0, 20.0, np.nan, 20.0])
    higher = viability.indicator_score(values, higher_is_better=True)
    lower = viability.indicator_score(values, higher_is_better=False)
    assert higher.tolist()[:3] == [0.0, 100.0, 50.0]
    assert higher.tolist()[4] == 50.0  # ties share the average rank
    assert np.isnan(higher.tolist()[3])
    assert lower.tolist()[:2] == [100.0, 0.0]


def test_indicator_score_of_a_yes_no_indicator() -> None:
    values = pd.Series([1.0, 0.0, 0.0, 0.0])
    assert viability.indicator_score(values, higher_is_better=False).tolist() == [0.0, 100.0, 100.0, 100.0]


def test_domain_scores_skip_missing_indicators_and_default_to_neutral() -> None:
    frame = feature_table.build_features(_profiles())
    frame.loc[0, "mean_temperature_c"] = np.nan  # climate: only extreme heat left
    frame.loc[1, ["mean_temperature_c", "extreme_heat_days"]] = np.nan  # no climate data
    scores = viability.domain_scores(frame)
    # Row 0 keeps its extreme-heat score: the lowest value, so 100.
    assert scores.loc[0, "climate_score"] == 100.0
    assert scores.loc[1, "climate_score"] == viability.NEUTRAL_SCORE
    assert scores.notna().all().all()


def test_suitability_is_the_weighted_mean_of_the_domains() -> None:
    scores = pd.DataFrame({f"{domain}_score": [100.0, 0.0] for domain in DOMAINS})
    scores.loc[1, "energy_score"] = 100.0
    result = viability.suitability_score(scores)
    assert result.tolist() == [100.0, viability.DOMAIN_WEIGHTS["energy"]]


# --------------------------------------------------------------------------
# Labels
# --------------------------------------------------------------------------


def _square(code: str, x0: float, y0: float) -> dict:
    ring = [[x0, y0], [x0 + 1, y0], [x0 + 1, y0 + 1], [x0, y0 + 1], [x0, y0]]
    return {"type": "Feature", "id": code, "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


def test_data_center_counts_locates_facilities() -> None:
    municipalities = {"features": [_square("28079", -4.0, 40.0), _square("08019", 2.0, 41.0)]}
    fac = [
        {"id": 1, "name": "A", "status": "ok", "latitude": 40.5, "longitude": -3.5, "net_count": 10},
        {"id": 2, "name": "B", "status": "ok", "latitude": 40.2, "longitude": -3.9, "net_count": 3},
        {"id": 3, "name": "C", "status": "ok", "latitude": 41.5, "longitude": 2.5, "net_count": 1},
        {"id": 4, "name": "At sea", "status": "ok", "latitude": 38.0, "longitude": 5.0, "net_count": 1},
        {"id": 5, "name": "Closed", "status": "deleted", "latitude": 41.5, "longitude": 2.5, "net_count": 1},
    ]
    counts = viability.data_center_counts(fac, municipalities)
    assert counts.to_dict() == {"28079": 2, "08019": 1}


# --------------------------------------------------------------------------
# Model
# --------------------------------------------------------------------------


class LinearStub:
    """Logistic regression with exact linear SHAP values, for tests without LightGBM."""

    def fit(self, x: pd.DataFrame, y: np.ndarray) -> LinearStub:
        self.means = x.mean().fillna(0)
        self.scales = x.std().replace(0, 1).fillna(1)
        self.model = LogisticRegression(max_iter=1000).fit(self._prepare(x), y)
        return self

    def _prepare(self, x: pd.DataFrame) -> pd.DataFrame:
        return (x.fillna(self.means) - self.means) / self.scales

    def predict_proba(self, x: pd.DataFrame) -> np.ndarray:
        return self.model.predict_proba(self._prepare(x))

    def predict(self, x: pd.DataFrame, pred_contrib: bool = False) -> np.ndarray:
        # Standardized features have mean zero, so each term is the SHAP value.
        contributions = self._prepare(x).to_numpy() * self.model.coef_[0]
        return np.column_stack([contributions, np.full(len(x), self.model.intercept_[0])])


def _synthetic(rows: int = 400, seed: int = 0) -> tuple[pd.DataFrame, pd.Series]:
    """Municipalities in 20 provinces; the large ones close to the grid host data centers."""
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame({name: rng.normal(size=rows) for name in FEATURE_NAMES})
    frame["population"] = rng.lognormal(8, 1.5, size=rows)
    frame["nearest_400kv_substation_km"] = rng.uniform(0, 100, size=rows)
    frame.loc[rng.choice(rows, 30, replace=False), "water_stress_index"] = np.nan
    frame["municipality_code"] = [f"{index % 20 + 1:02d}{index:03d}" for index in range(rows)]
    frame["municipality_name"] = [f"Town {index}" for index in range(rows)]
    frame["province_code"] = [f"{index % 20 + 1:02d}" for index in range(rows)]
    frame["region_code"] = "13"
    frame["latitude"], frame["longitude"], frame["area_km2"] = 40.0, -3.0, 10.0
    signal = np.log(frame["population"]) - frame["nearest_400kv_substation_km"] / 25
    hosts = frame.loc[signal.nlargest(40).index, "municipality_code"]
    counts = pd.Series(1, index=hosts.to_numpy(), name="data_centers")
    return frame[ID_COLUMNS + FEATURE_NAMES], counts


def test_cross_validation_scores_every_municipality_out_of_province() -> None:
    frame, counts = _synthetic()
    y = frame["municipality_code"].isin(counts.index).to_numpy().astype(int)
    probabilities, folds = viability.cross_validated_probabilities(
        frame[MODEL_FEATURES], y, frame["province_code"].to_numpy(), model_factory=LinearStub
    )
    assert not np.isnan(probabilities).any()
    assert sum(fold["municipalities"] for fold in folds) == len(frame)
    assert sum(fold["positives"] for fold in folds) == y.sum()
    assert sum(fold["provinces"] for fold in folds) == 20  # each province tested once
    assert viability.ranking_metrics(y, probabilities)["roc_auc"] > 0.9


def test_ranking_metrics() -> None:
    y = np.array([1, 0, 0, 1, 0, 0, 0, 0, 0, 0] * 10)
    perfect = viability.ranking_metrics(y, y.astype(float))
    assert perfect["roc_auc"] == 1.0
    assert perfect["recall_top_5pct"] == pytest.approx(5 / 20)


def test_score_builds_the_tables_and_report() -> None:
    frame, counts = _synthetic()
    table, drivers, importance, oof, _, report = viability.score(
        frame, counts, scored_at=pd.Timestamp("2026-12-09 16:00"), candidates={"stub": LinearStub}
    )
    assert len(table) == len(frame)
    assert table["viability_score"].between(0, 100).all()
    assert table["viability_rank"].min() == 1
    assert table["data_centers"].sum() == 40
    assert table["market_fit_score"].max() == 100.0
    expected = viability.SUITABILITY_WEIGHT * table["suitability_score"] + viability.MARKET_WEIGHT * table["market_fit_score"]
    assert np.allclose(table["viability_score"], expected, atol=0.01)

    assert len(drivers) == len(frame) * len(MODEL_FEATURES)
    assert drivers["domain"].notna().all()
    one = drivers[drivers["municipality_code"] == frame["municipality_code"].iloc[5]].set_index("feature")
    assert one.loc["population", "feature_value"] == pytest.approx(frame["population"].iloc[5])

    assert report["shap_additivity_max_error"] < 1e-6
    assert report["cross_validation"]["model"]["roc_auc"] > 0.9
    assert report["selected_model"] == "stub"
    assert set(report["domain_importance_pct"]) <= set(DOMAINS)
    assert importance["mean_abs_shap"].is_monotonic_decreasing
    assert len(oof) == len(frame)

    viability.validate(table.assign(viability_rank=table["viability_rank"]), report)


def test_validate_rejects_a_weak_model() -> None:
    frame, counts = _synthetic()
    table, _, _, _, _, report = viability.score(frame, counts, candidates={"stub": LinearStub})
    report["cross_validation"]["model"]["roc_auc"] = 0.6
    with pytest.raises(ValueError, match="ROC AUC"):
        viability.validate(table, report)


class NoiseStub(LinearStub):
    """A model that ignores the indicators."""

    def predict_proba(self, x: pd.DataFrame) -> np.ndarray:
        noise = np.random.default_rng(len(x)).random(len(x))
        return np.column_stack([1 - noise, noise])


def test_score_keeps_the_candidate_with_the_best_average_precision() -> None:
    frame, counts = _synthetic()
    _, _, _, _, model, report = viability.score(frame, counts, candidates={"noise": NoiseStub, "linear": LinearStub})
    assert report["selected_model"] == "linear"
    assert isinstance(model, LinearStub) and not isinstance(model, NoiseStub)
    candidates = report["cross_validation"]["candidates"]
    assert candidates["linear"]["average_precision"] > candidates["noise"]["average_precision"]
    assert "average_precision_sd" in candidates["noise"]


def test_sparse_logistic_model_explains_its_output_exactly() -> None:
    frame, counts = _synthetic()
    x = frame[MODEL_FEATURES]
    y = frame["municipality_code"].isin(counts.index).to_numpy().astype(int)
    model = viability.SparseLogisticModel().fit(x, y)
    assert "population" in model.log_columns  # skewed and positive
    contributions = model.predict(x, pred_contrib=True)
    probability = model.predict_proba(x)[:, 1]
    assert np.allclose(contributions.sum(axis=1), np.log(probability / (1 - probability)))
    # The L1 penalty drops most of the noise indicators.
    assert (model.model.coef_[0] == 0).sum() > len(MODEL_FEATURES) / 2
    assert viability.ranking_metrics(y, probability)["roc_auc"] > 0.9


def test_score_with_lightgbm() -> None:
    pytest.importorskip("lightgbm")
    frame, counts = _synthetic(rows=600, seed=1)
    table, _, _, _, _, report = viability.score(frame, counts)
    assert set(report["cross_validation"]["candidates"]) == {"lightgbm", "sparse_logistic"}
    assert report["shap_additivity_max_error"] < 1e-6
    assert report["cross_validation"]["model"]["roc_auc"] > 0.8
    assert table["market_probability"].between(0, 1).all()
    # The model finds the two signals the labels were made from.
    top = report["domain_importance_pct"]
    assert max(top, key=top.get) in {"socioeconomic", "energy"}
