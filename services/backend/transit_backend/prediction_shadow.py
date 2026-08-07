import json
import math
import sqlite3
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from .outcomes import JourneyResolution, ResolvedOutcome
from .schedule_index import ScheduledJourneyOccurrence

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
MODEL_NAME = "hierarchical-operation-risk"
MODEL_VERSION = "1.0.0"
FEATURE_SCHEMA_VERSION = "operation-risk-v1"
MODEL_CONFIG: dict[str, Any] = {
    "timezone": "Asia/Jerusalem",
    "timeBucketMinutes": 30,
    "recencyHalfLifeDays": 56,
    "fixedPriorNotOperated": 0.02,
    "minimumExactEvidence": 8,
    "minimumRouteEvidence": 30,
    "riskThreshold": 0.20,
    "minimumTrainingDays": 56,
    "testFoldDays": 7,
}


@dataclass
class WeightedCounts:
    operated: float = 0
    not_operated: float = 0
    raw_count: int = 0

    def add(self, label: int, weight: float) -> None:
        if label:
            self.not_operated += weight
        else:
            self.operated += weight
        self.raw_count += 1

    @property
    def weighted_total(self) -> float:
        return self.operated + self.not_operated


@dataclass(frozen=True)
class OperationRiskPrediction:
    probability_not_operated: float
    probability_operated: float
    uncertainty: float
    status: str
    exact_evidence_count: int
    route_evidence_count: int
    base_risk: float
    features: dict[str, str | int]
    model_version: str = MODEL_VERSION


@dataclass(frozen=True)
class ShadowJourneyPrediction:
    journey_key: str
    scheduled_at: datetime
    route_id: str
    route_label: str
    operator_id: str
    operator_name: str
    mode: str
    direction_id: int | None
    source_cutoff_at: datetime
    risk: OperationRiskPrediction


@dataclass(frozen=True)
class BacktestFold:
    train_end: str
    test_start: str
    test_end: str
    scheduled_count: int
    labeled_count: int
    eligible_prediction_count: int


@dataclass(frozen=True)
class OperationBacktest:
    model_name: str
    model_version: str
    feature_schema_version: str
    model_config: dict[str, Any]
    training_start: str | None
    training_end: str | None
    test_start: str | None
    test_end: str | None
    scheduled_count: int
    labeled_count: int
    folds: tuple[BacktestFold, ...]
    metrics: dict[str, Any]
    quality_gates: dict[str, bool]
    status: str


class HierarchicalOperationModel:
    def __init__(self, *, half_life_days: float = 56) -> None:
        if half_life_days <= 0:
            raise ValueError("Prediction half-life must be positive")
        self.half_life_days = half_life_days
        self.cutoff: datetime | None = None
        self.global_counts = WeightedCounts()
        self.mode_counts: dict[str, WeightedCounts] = defaultdict(WeightedCounts)
        self.operator_counts: dict[tuple[str, str], WeightedCounts] = defaultdict(WeightedCounts)
        self.route_counts: dict[tuple[str, int], WeightedCounts] = defaultdict(WeightedCounts)
        self.exact_counts: dict[tuple[str, int, int, int], WeightedCounts] = defaultdict(
            WeightedCounts
        )

    def fit(
        self, records: list[JourneyResolution], *, cutoff: datetime
    ) -> "HierarchicalOperationModel":
        self.global_counts = WeightedCounts()
        self.mode_counts = defaultdict(WeightedCounts)
        self.operator_counts = defaultdict(WeightedCounts)
        self.route_counts = defaultdict(WeightedCounts)
        self.exact_counts = defaultdict(WeightedCounts)
        self.cutoff = _aware_utc(cutoff)
        for record in records:
            label = _label(record)
            scheduled = _aware_utc(record.scheduled_at)
            if label is None or scheduled >= self.cutoff:
                continue
            age_days = max(0.0, (self.cutoff - scheduled).total_seconds() / 86_400)
            weight = 0.5 ** (age_days / self.half_life_days)
            features = _features(record)
            self.global_counts.add(label, weight)
            self.mode_counts[record.mode].add(label, weight)
            self.operator_counts[(record.operator_id, record.mode)].add(label, weight)
            self.route_counts[(record.route_id, features["directionId"])].add(label, weight)
            self.exact_counts[
                (
                    record.route_id,
                    features["directionId"],
                    features["weekday"],
                    features["timeBucket"],
                )
            ].add(label, weight)
        return self

    def predict(self, record: JourneyResolution) -> OperationRiskPrediction:
        return self._predict_values(
            route_id=record.route_id,
            operator_id=record.operator_id,
            mode=record.mode,
            direction_id=record.direction_id,
            scheduled_at=record.scheduled_at,
        )

    def predict_occurrence(
        self, occurrence: ScheduledJourneyOccurrence
    ) -> OperationRiskPrediction:
        return self._predict_values(
            route_id=occurrence.route_id,
            operator_id=occurrence.operator_id,
            mode=occurrence.mode,
            direction_id=occurrence.direction_id,
            scheduled_at=occurrence.scheduled_at,
        )

    def _predict_values(
        self,
        *,
        route_id: str,
        operator_id: str,
        mode: str,
        direction_id: int | None,
        scheduled_at: datetime,
    ) -> OperationRiskPrediction:
        if self.cutoff is None:
            raise RuntimeError("Prediction model must be fitted before use")
        features = _feature_values(
            route_id=route_id,
            operator_id=operator_id,
            mode=mode,
            direction_id=direction_id,
            scheduled_at=scheduled_at,
        )
        direction = features["directionId"]
        global_risk = _smoothed_risk(self.global_counts, prior_risk=0.02, prior_strength=100)
        mode_evidence = self.mode_counts[mode]
        operator = self.operator_counts[(operator_id, mode)]
        route = self.route_counts[(route_id, direction)]
        exact = self.exact_counts[
            (route_id, direction, features["weekday"], features["timeBucket"])
        ]
        risk = global_risk
        risk = _blend(
            risk,
            _smoothed_risk(mode_evidence, risk, 50),
            mode_evidence.weighted_total,
            200,
        )
        risk = _blend(risk, _smoothed_risk(operator, risk, 30), operator.weighted_total, 100)
        risk = _blend(risk, _smoothed_risk(route, risk, 20), route.weighted_total, 50)
        risk = _blend(risk, _smoothed_risk(exact, risk, 12), exact.weighted_total, 12)
        effective_evidence = 100 + exact.weighted_total
        uncertainty = 1.96 * math.sqrt(risk * (1 - risk) / (effective_evidence + 1))
        status = (
            "eligible"
            if exact.raw_count >= 8 and route.raw_count >= 30
            else "learning"
        )
        return OperationRiskPrediction(
            probability_not_operated=round(risk, 6),
            probability_operated=round(1 - risk, 6),
            uncertainty=round(uncertainty, 6),
            status=status,
            exact_evidence_count=exact.raw_count,
            route_evidence_count=route.raw_count,
            base_risk=round(global_risk, 6),
            features=features,
        )


def generate_shadow_predictions(
    training_records: tuple[JourneyResolution, ...],
    occurrences: tuple[ScheduledJourneyOccurrence, ...],
    *,
    cutoff: datetime,
) -> tuple[ShadowJourneyPrediction, ...]:
    instant = _aware_utc(cutoff)
    model = HierarchicalOperationModel().fit(list(training_records), cutoff=instant)
    return tuple(
        ShadowJourneyPrediction(
            journey_key=occurrence.journey_key,
            scheduled_at=occurrence.scheduled_at,
            route_id=occurrence.route_id,
            route_label=occurrence.route_label,
            operator_id=occurrence.operator_id,
            operator_name=occurrence.operator_name,
            mode=occurrence.mode,
            direction_id=occurrence.direction_id,
            source_cutoff_at=instant,
            risk=model.predict_occurrence(occurrence),
        )
        for occurrence in occurrences
    )


def time_split_backtest(
    records: tuple[JourneyResolution, ...],
    *,
    minimum_training_days: int = 56,
    fold_days: int = 7,
    risk_threshold: float = 0.20,
) -> OperationBacktest:
    if minimum_training_days < 7 or fold_days < 1:
        raise ValueError("Prediction backtest windows are too short")
    if not 0 < risk_threshold < 1:
        raise ValueError("Prediction risk threshold must be between zero and one")
    ordered = sorted(records, key=lambda item: _aware_utc(item.scheduled_at))
    if not ordered:
        return _empty_backtest()
    first = _aware_utc(ordered[0].scheduled_at)
    last = _aware_utc(ordered[-1].scheduled_at)
    cursor = first + timedelta(days=minimum_training_days)
    predictions: list[tuple[int, float, bool, float]] = []
    route_predictions: dict[str, list[tuple[int, float, bool, float]]] = defaultdict(list)
    route_modes: dict[str, set[str]] = defaultdict(set)
    folds: list[BacktestFold] = []
    tested_scheduled = 0
    while cursor <= last:
        fold_end = min(cursor + timedelta(days=fold_days), last + timedelta(microseconds=1))
        training = [item for item in ordered if _aware_utc(item.scheduled_at) < cursor]
        test = [
            item
            for item in ordered
            if cursor <= _aware_utc(item.scheduled_at) < fold_end
        ]
        if not test:
            cursor = fold_end
            continue
        model = HierarchicalOperationModel().fit(training, cutoff=cursor)
        labeled = 0
        eligible = 0
        for item in test:
            label = _label(item)
            if label is None:
                continue
            prediction = model.predict(item)
            labeled += 1
            eligible += int(prediction.status == "eligible")
            predictions.append(
                (
                    label,
                    prediction.probability_not_operated,
                    prediction.status == "eligible",
                    prediction.base_risk,
                )
            )
            route_predictions[item.route_id].append(predictions[-1])
            route_modes[item.route_id].add(item.mode)
        tested_scheduled += len(test)
        folds.append(
            BacktestFold(
                train_end=cursor.isoformat(),
                test_start=cursor.isoformat(),
                test_end=fold_end.isoformat(),
                scheduled_count=len(test),
                labeled_count=labeled,
                eligible_prediction_count=eligible,
            )
        )
        cursor = fold_end

    metrics = _metrics(predictions, tested_scheduled, risk_threshold)
    metrics["sourceScheduledCount"] = len(ordered)
    metrics["sourceLabeledCount"] = sum(_label(item) is not None for item in ordered)
    metrics["historyDays"] = round((last - first).total_seconds() / 86_400, 3)
    route_evaluations: dict[str, dict[str, float | int | bool | None]] = {}
    activation_eligible_routes = []
    for route_id, route_items in sorted(route_predictions.items()):
        if len(route_items) < 100:
            continue
        route_metrics = _metrics(route_items, len(route_items), risk_threshold)
        route_mode = next(iter(route_modes[route_id])) if len(route_modes[route_id]) == 1 else None
        eligible = bool(
            route_mode is not None
            and route_metrics["predictedNoShows"] >= 5
            and route_metrics["noShowPrecision"] is not None
            and route_metrics["noShowPrecision"] >= 0.95
            and route_metrics["falsePositiveRate"] <= 0.005
            and route_metrics["calibrationError"] is not None
            and route_metrics["calibrationError"] <= 0.05
            and route_metrics["brierScore"] is not None
            and route_metrics["baseBrierScore"] is not None
            and route_metrics["brierScore"] < route_metrics["baseBrierScore"]
        )
        route_evaluations[route_id] = {
            **route_metrics,
            "mode": route_mode,
            "activationEligible": eligible,
        }
        if eligible:
            activation_eligible_routes.append(route_id)
    metrics["routeEvaluations"] = route_evaluations
    metrics["activationEligibleRoutes"] = activation_eligible_routes
    gates = {
        "minimumResolvedOccurrences": metrics["labeledCount"] >= 500,
        "minimumTimeFolds": len(folds) >= 4,
        "minimumLabelCoverage": metrics["labelCoverage"] >= 0.90,
        "minimumNoShowPrecision": (
            metrics["noShowPrecision"] is not None
            and metrics["noShowPrecision"] >= 0.95
        ),
        "maximumFalsePositiveRate": metrics["falsePositiveRate"] <= 0.005,
        "betterThanBaseBrier": (
            metrics["brierScore"] is not None
            and metrics["baseBrierScore"] is not None
            and metrics["brierScore"] < metrics["baseBrierScore"]
        ),
        "maximumCalibrationError": (
            metrics["calibrationError"] is not None
            and metrics["calibrationError"] <= 0.05
        ),
        "atLeastOneSafeRoute": bool(activation_eligible_routes),
    }
    if metrics["labeledCount"] < 500 or len(folds) < 4:
        status = "insufficient_data"
    else:
        status = "shadow_candidate" if all(gates.values()) else "rejected"
    return OperationBacktest(
        model_name=MODEL_NAME,
        model_version=MODEL_VERSION,
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        model_config={
            **MODEL_CONFIG,
            "minimumTrainingDays": minimum_training_days,
            "testFoldDays": fold_days,
            "riskThreshold": risk_threshold,
        },
        training_start=first.isoformat(),
        training_end=folds[0].train_end if folds else last.isoformat(),
        test_start=folds[0].test_start if folds else None,
        test_end=folds[-1].test_end if folds else None,
        scheduled_count=tested_scheduled,
        labeled_count=int(metrics["labeledCount"]),
        folds=tuple(folds),
        metrics=metrics,
        quality_gates=gates,
        status=status,
    )


class PredictionAuditStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS operation_backtests(
                  id TEXT PRIMARY KEY,
                  model_name TEXT NOT NULL,
                  model_version TEXT NOT NULL,
                  feature_schema_version TEXT NOT NULL,
                  model_config_json TEXT NOT NULL,
                  training_start TEXT,
                  training_end TEXT,
                  test_start TEXT,
                  test_end TEXT,
                  scheduled_count INTEGER NOT NULL,
                  labeled_count INTEGER NOT NULL,
                  metrics_json TEXT NOT NULL,
                  gates_json TEXT NOT NULL,
                  folds_json TEXT NOT NULL,
                  status TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS operation_shadow_predictions(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  journey_key TEXT NOT NULL,
                  scheduled_at TEXT NOT NULL,
                  route_id TEXT NOT NULL,
                  route_label TEXT NOT NULL,
                  operator_id TEXT NOT NULL,
                  operator_name TEXT NOT NULL,
                  mode TEXT NOT NULL,
                  direction_id INTEGER,
                  probability_not_operated REAL NOT NULL,
                  base_risk REAL NOT NULL DEFAULT 0.02,
                  uncertainty REAL NOT NULL,
                  evidence_status TEXT NOT NULL,
                  exact_evidence_count INTEGER NOT NULL,
                  route_evidence_count INTEGER NOT NULL,
                  features_json TEXT NOT NULL,
                  model_version TEXT NOT NULL,
                  source_cutoff_at TEXT NOT NULL,
                  created_at TEXT NOT NULL,
                  UNIQUE(journey_key, model_version, source_cutoff_at)
                );
                """
            )
            prediction_columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(operation_shadow_predictions)"
                )
            }
            if "base_risk" not in prediction_columns:
                connection.execute(
                    "ALTER TABLE operation_shadow_predictions "
                    "ADD COLUMN base_risk REAL NOT NULL DEFAULT 0.02"
                )

    def save(self, result: OperationBacktest, *, created_at: datetime | None = None) -> str:
        audit_id = str(uuid4())
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO operation_backtests VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    result.model_name,
                    result.model_version,
                    result.feature_schema_version,
                    json.dumps(result.model_config, sort_keys=True),
                    result.training_start,
                    result.training_end,
                    result.test_start,
                    result.test_end,
                    result.scheduled_count,
                    result.labeled_count,
                    json.dumps(result.metrics, sort_keys=True),
                    json.dumps(result.quality_gates, sort_keys=True),
                    json.dumps([asdict(fold) for fold in result.folds], sort_keys=True),
                    result.status,
                    _aware_utc(created_at or datetime.now(UTC)).isoformat(),
                ),
            )
        return audit_id

    def latest(self) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM operation_backtests ORDER BY created_at DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "modelName": row["model_name"],
            "modelVersion": row["model_version"],
            "modelConfig": json.loads(row["model_config_json"]),
            "status": row["status"],
            "metrics": json.loads(row["metrics_json"]),
            "qualityGates": json.loads(row["gates_json"]),
            "createdAt": row["created_at"],
        }

    def export_rows(self, *, limit: int = 100) -> list[dict[str, Any]]:
        if limit not in range(1, 1001):
            raise ValueError("Prediction audit export limit must be between 1 and 1000")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM operation_backtests ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "model_name": row["model_name"],
                "model_version": row["model_version"],
                "feature_schema_version": row["feature_schema_version"],
                "model_config": json.loads(row["model_config_json"]),
                "training_start": row["training_start"],
                "training_end": row["training_end"],
                "test_start": row["test_start"],
                "test_end": row["test_end"],
                "scheduled_count": row["scheduled_count"],
                "labeled_count": row["labeled_count"],
                "metrics": json.loads(row["metrics_json"]),
                "quality_gates": json.loads(row["gates_json"]),
                "folds": json.loads(row["folds_json"]),
                "status": row["status"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def save_predictions(
        self,
        predictions: tuple[ShadowJourneyPrediction, ...],
        *,
        created_at: datetime | None = None,
    ) -> int:
        instant = _aware_utc(created_at or datetime.now(UTC)).isoformat()
        values = [
            (
                item.journey_key,
                _aware_utc(item.scheduled_at).isoformat(),
                item.route_id,
                item.route_label,
                item.operator_id,
                item.operator_name,
                item.mode,
                item.direction_id,
                item.risk.probability_not_operated,
                item.risk.base_risk,
                item.risk.uncertainty,
                item.risk.status,
                item.risk.exact_evidence_count,
                item.risk.route_evidence_count,
                json.dumps(item.risk.features, sort_keys=True),
                item.risk.model_version,
                _aware_utc(item.source_cutoff_at).isoformat(),
                instant,
            )
            for item in predictions
        ]
        if not values:
            return 0
        with self._connect() as connection:
            cursor = connection.executemany(
                """
                INSERT OR IGNORE INTO operation_shadow_predictions(
                  journey_key, scheduled_at, route_id, route_label, operator_id,
                  operator_name, mode, direction_id, probability_not_operated,
                  base_risk, uncertainty, evidence_status, exact_evidence_count,
                  route_evidence_count, features_json, model_version,
                  source_cutoff_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )
        return cursor.rowcount

    def export_prediction_rows(self, *, limit: int = 5000) -> list[dict[str, Any]]:
        if limit not in range(1, 5001):
            raise ValueError("Shadow prediction export limit must be between 1 and 5000")
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM operation_shadow_predictions
                ORDER BY source_cutoff_at DESC, id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "journey_key": row["journey_key"],
                "scheduled_at": row["scheduled_at"],
                "route_id": row["route_id"],
                "route_label": row["route_label"],
                "operator_id": row["operator_id"],
                "operator_name": row["operator_name"],
                "mode": row["mode"],
                "direction_id": row["direction_id"],
                "probability_not_operated": row["probability_not_operated"],
                "base_risk": row["base_risk"],
                "uncertainty": row["uncertainty"],
                "evidence_status": row["evidence_status"],
                "exact_evidence_count": row["exact_evidence_count"],
                "route_evidence_count": row["route_evidence_count"],
                "features": json.loads(row["features_json"]),
                "model_version": row["model_version"],
                "source_cutoff_at": row["source_cutoff_at"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection


def _features(record: JourneyResolution) -> dict[str, str | int]:
    return _feature_values(
        route_id=record.route_id,
        operator_id=record.operator_id,
        mode=record.mode,
        direction_id=record.direction_id,
        scheduled_at=record.scheduled_at,
    )


def _feature_values(
    *,
    route_id: str,
    operator_id: str,
    mode: str,
    direction_id: int | None,
    scheduled_at: datetime,
) -> dict[str, str | int]:
    local = _aware_utc(scheduled_at).astimezone(ISRAEL_TZ)
    return {
        "routeId": route_id,
        "operatorId": operator_id,
        "mode": mode,
        "directionId": direction_id if direction_id is not None else -1,
        "weekday": local.weekday(),
        "timeBucket": local.hour * 2 + local.minute // 30,
    }


def _label(record: JourneyResolution) -> int | None:
    if record.outcome == ResolvedOutcome.OPERATED:
        return 0
    if record.outcome in {
        ResolvedOutcome.OFFICIAL_CANCELLED,
        ResolvedOutcome.LIKELY_NOT_OPERATED,
    }:
        return 1
    return None


def _smoothed_risk(
    counts: WeightedCounts, prior_risk: float, prior_strength: float
) -> float:
    return (prior_risk * prior_strength + counts.not_operated) / (
        prior_strength + counts.weighted_total
    )


def _blend(base: float, specific: float, evidence: float, shrinkage: float) -> float:
    weight = evidence / (evidence + shrinkage) if evidence else 0
    return base * (1 - weight) + specific * weight


def _metrics(
    predictions: list[tuple[int, float, bool, float]],
    scheduled_count: int,
    threshold: float,
) -> dict[str, float | int | None]:
    if not predictions:
        return {
            "labeledCount": 0,
            "labelCoverage": 0,
            "eligiblePredictionCoverage": 0,
            "brierScore": None,
            "baseBrierScore": None,
            "calibrationError": None,
            "noShowPrecision": None,
            "noShowRecall": 0,
            "falsePositiveRate": 0,
            "predictedNoShows": 0,
        }
    labels = [item[0] for item in predictions]
    probabilities = [item[1] for item in predictions]
    base_probabilities = [item[3] for item in predictions]
    flags = [eligible and probability >= threshold for _, probability, eligible, _ in predictions]
    true_positive = sum(flag and label == 1 for flag, label in zip(flags, labels, strict=True))
    false_positive = sum(flag and label == 0 for flag, label in zip(flags, labels, strict=True))
    positives = sum(labels)
    negatives = len(labels) - positives
    predicted = true_positive + false_positive
    return {
        "labeledCount": len(labels),
        "labelCoverage": round(len(labels) / scheduled_count, 6) if scheduled_count else 0,
        "eligiblePredictionCoverage": round(
            sum(item[2] for item in predictions) / len(predictions), 6
        ),
        "brierScore": round(
            sum((probability - label) ** 2 for probability, label in zip(probabilities, labels, strict=True))
            / len(labels),
            8,
        ),
        "baseBrierScore": round(
            sum((probability - label) ** 2 for probability, label in zip(base_probabilities, labels, strict=True))
            / len(labels),
            8,
        ),
        "calibrationError": round(_calibration_error(labels, probabilities), 8),
        "noShowPrecision": round(true_positive / predicted, 6) if predicted else None,
        "noShowRecall": round(true_positive / positives, 6) if positives else 0,
        "falsePositiveRate": round(false_positive / negatives, 6) if negatives else 0,
        "predictedNoShows": predicted,
    }


def _calibration_error(labels: list[int], probabilities: list[float]) -> float:
    bins: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for label, probability in zip(labels, probabilities, strict=True):
        bins[min(9, int(probability * 10))].append((label, probability))
    total = len(labels)
    return sum(
        len(items)
        / total
        * abs(
            sum(item[0] for item in items) / len(items)
            - sum(item[1] for item in items) / len(items)
        )
        for items in bins.values()
    )


def _empty_backtest() -> OperationBacktest:
    metrics = _metrics([], 0, 0.20)
    metrics.update(
        {"sourceScheduledCount": 0, "sourceLabeledCount": 0, "historyDays": 0}
    )
    gates = {
        "minimumResolvedOccurrences": False,
        "minimumTimeFolds": False,
        "minimumLabelCoverage": False,
        "minimumNoShowPrecision": False,
        "maximumFalsePositiveRate": True,
        "betterThanBaseBrier": False,
        "maximumCalibrationError": False,
        "atLeastOneSafeRoute": False,
    }
    return OperationBacktest(
        model_name=MODEL_NAME,
        model_version=MODEL_VERSION,
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        model_config=MODEL_CONFIG,
        training_start=None,
        training_end=None,
        test_start=None,
        test_end=None,
        scheduled_count=0,
        labeled_count=0,
        folds=(),
        metrics=metrics,
        quality_gates=gates,
        status="insufficient_data",
    )


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
