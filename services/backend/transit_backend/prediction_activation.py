import json
import math
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from .outcomes import JourneyResolution, ResolvedOutcome
from .prediction_shadow import PredictionAuditStore
from .sqlite_runtime import sqlite_connection

ALLOWED_MODES = {"bus", "rail", "light_rail"}
CONFIRMED_CURRENT_STATES = {"live", "confirmed", "likely_not_arriving"}


class PredictionActivationError(RuntimeError):
    pass


@dataclass(frozen=True)
class ActivationPolicy:
    risk_threshold: float = 0.20
    maximum_forecast_age_hours: int = 6
    minimum_matured_decisions: int = 100
    minimum_model_signals: int = 5
    minimum_published_warnings: int = 3
    minimum_label_coverage: float = 0.90
    minimum_warning_precision: float = 0.95
    maximum_false_positive_rate: float = 0.005
    maximum_calibration_error: float = 0.05
    emergency_false_positives: int = 2

    def __post_init__(self) -> None:
        if not 0 < self.risk_threshold < 1:
            raise ValueError("Activation risk threshold must be between zero and one")
        if self.maximum_forecast_age_hours not in range(1, 25):
            raise ValueError("Forecast age must be between one and 24 hours")
        if self.minimum_matured_decisions < 20:
            raise ValueError("Activation monitoring requires at least 20 decisions")
        if self.minimum_model_signals < 1 or self.minimum_published_warnings < 1:
            raise ValueError("Activation monitoring signal counts must be positive")
        for value in (
            self.minimum_label_coverage,
            self.minimum_warning_precision,
            self.maximum_false_positive_rate,
            self.maximum_calibration_error,
        ):
            if not 0 <= value <= 1:
                raise ValueError("Activation quality thresholds must be probabilities")


@dataclass(frozen=True)
class OperationRiskAdvisory:
    status: str
    risk_level: str
    message: str
    source_label: str
    model_version: str
    source_cutoff_at: datetime
    exact_evidence_count: int
    route_evidence_count: int

    def as_api(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "riskLevel": self.risk_level,
            "message": self.message,
            "sourceLabel": self.source_label,
            "modelVersion": self.model_version,
            "sourceCutoffAt": self.source_cutoff_at.isoformat(),
            "exactEvidenceCount": self.exact_evidence_count,
            "routeEvidenceCount": self.route_evidence_count,
        }


@dataclass(frozen=True)
class ActivationReview:
    activation_id: str
    status: str
    metrics: dict[str, float | int | None]
    quality_gates: dict[str, bool]
    reason_code: str
    reviewed_at: datetime


class PredictionActivationStore:
    def __init__(
        self,
        path: str | Path,
        *,
        policy: ActivationPolicy | None = None,
    ) -> None:
        self.path = Path(path)
        self.policy = policy or ActivationPolicy()
        PredictionAuditStore(self.path)
        self._initialize()

    def activate(
        self,
        route_id: str,
        mode: str,
        *,
        audit_id: str | None = None,
        activated_at: datetime | None = None,
    ) -> dict[str, Any]:
        route = route_id.strip()
        if not route or len(route) > 128:
            raise ValueError("Activation route identifier is invalid")
        if mode not in ALLOWED_MODES:
            raise ValueError("Activation mode is not supported")
        instant = _aware_utc(activated_at or datetime.now(UTC))
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            audit = connection.execute(
                "SELECT * FROM operation_backtests WHERE id = ?"
                if audit_id
                else "SELECT * FROM operation_backtests ORDER BY created_at DESC LIMIT 1",
                (audit_id,) if audit_id else (),
            ).fetchone()
            if audit is None:
                raise PredictionActivationError("No matching model backtest exists")
            metrics = json.loads(audit["metrics_json"])
            gates = json.loads(audit["gates_json"])
            model_config = json.loads(audit["model_config_json"])
            route_evaluation = (metrics.get("routeEvaluations") or {}).get(route)
            if audit["status"] != "shadow_candidate" or not gates or not all(gates.values()):
                raise PredictionActivationError("The model did not pass every global quality gate")
            if not route_evaluation or route_evaluation.get("activationEligible") is not True:
                raise PredictionActivationError("The route did not pass route-level quality gates")
            if route_evaluation.get("mode") != mode:
                raise PredictionActivationError("The audited route mode does not match activation")
            if not math.isclose(
                float(model_config.get("riskThreshold", -1)),
                self.policy.risk_threshold,
                abs_tol=1e-9,
            ):
                raise PredictionActivationError(
                    "The audited risk threshold does not match the activation policy"
                )
            existing = connection.execute(
                """
                SELECT * FROM operation_model_activations
                WHERE route_id = ? AND mode = ? AND state = 'active'
                """,
                (route, mode),
            ).fetchone()
            if existing is not None:
                if existing["audit_id"] == audit["id"]:
                    return _activation_row(existing)
                raise PredictionActivationError("A different model is already active for this route")
            activation_id = str(uuid4())
            connection.execute(
                """
                INSERT INTO operation_model_activations(
                  id, audit_id, route_id, mode, model_version, risk_threshold,
                  policy_json, activation_metrics_json, state, reason_code,
                  activated_at, deactivated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active',
                          'quality_gates_passed', ?, NULL)
                """,
                (
                    activation_id,
                    audit["id"],
                    route,
                    mode,
                    audit["model_version"],
                    self.policy.risk_threshold,
                    json.dumps(asdict(self.policy), sort_keys=True),
                    json.dumps(route_evaluation, sort_keys=True),
                    _iso(instant),
                ),
            )
            row = connection.execute(
                "SELECT * FROM operation_model_activations WHERE id = ?",
                (activation_id,),
            ).fetchone()
        return _activation_row(row)

    def active_activations(self) -> tuple[dict[str, Any], ...]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM operation_model_activations
                WHERE state = 'active' ORDER BY activated_at, route_id
                """
            ).fetchall()
        return tuple(_activation_row(row) for row in rows)

    def advisory_for_journey_point(
        self,
        journey_point_id: str,
        *,
        now: datetime | None = None,
        channel: str = "api",
        current_status: str = "scheduled_only",
    ) -> OperationRiskAdvisory | None:
        journey_key = _journey_key(journey_point_id)
        if channel not in {"api", "nearby", "push"}:
            raise ValueError("Unknown prediction advisory channel")
        instant = _aware_utc(now or datetime.now(UTC))
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT p.*, a.id AS activation_id, a.risk_threshold,
                       a.activated_at AS activation_started_at
                FROM operation_shadow_predictions p
                JOIN operation_model_activations a
                  ON a.route_id = p.route_id
                 AND a.mode = p.mode
                 AND a.model_version = p.model_version
                 AND a.state = 'active'
                WHERE p.journey_key = ?
                  AND p.created_at >= a.activated_at
                ORDER BY p.source_cutoff_at DESC, p.id DESC LIMIT 1
                """,
                (journey_key,),
            ).fetchone()
            if row is None:
                return None
            probability = float(row["probability_not_operated"])
            uncertainty = float(row["uncertainty"])
            threshold = float(row["risk_threshold"])
            source_cutoff = _parse_iso(row["source_cutoff_at"])
            scheduled = _parse_iso(row["scheduled_at"])
            model_signal = row["evidence_status"] == "eligible" and probability >= threshold
            lower_bound = max(0.0, probability - uncertainty)
            stale = (
                source_cutoff > instant
                or instant - source_cutoff
                > timedelta(hours=self.policy.maximum_forecast_age_hours)
            )
            expired = scheduled < instant - timedelta(minutes=30)
            current_evidence = current_status in CONFIRMED_CURRENT_STATES
            warning_issued = bool(
                model_signal
                and lower_bound >= threshold
                and not stale
                and not expired
                and not current_evidence
            )
            reason_code = _decision_reason(
                row["evidence_status"],
                model_signal=model_signal,
                lower_bound=lower_bound,
                threshold=threshold,
                stale=stale,
                expired=expired,
                current_evidence=current_evidence,
                warning_issued=warning_issued,
            )
            connection.execute(
                """
                INSERT INTO operation_prediction_decisions(
                  activation_id, journey_key, journey_point_id, route_id, mode,
                  scheduled_at, probability_not_operated, base_risk, uncertainty,
                  model_signal, warning_issued, channel, reason_code,
                  model_version, source_cutoff_at, decided_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(activation_id, journey_key, channel, source_cutoff_at)
                DO UPDATE SET
                  model_signal = MAX(model_signal, excluded.model_signal),
                  warning_issued = MAX(warning_issued, excluded.warning_issued),
                  reason_code = CASE
                    WHEN excluded.warning_issued = 1 THEN excluded.reason_code
                    ELSE reason_code
                  END,
                  decided_at = MAX(decided_at, excluded.decided_at)
                """,
                (
                    row["activation_id"],
                    journey_key,
                    journey_point_id,
                    row["route_id"],
                    row["mode"],
                    row["scheduled_at"],
                    probability,
                    float(row["base_risk"]),
                    uncertainty,
                    int(model_signal),
                    int(warning_issued),
                    channel,
                    reason_code,
                    row["model_version"],
                    row["source_cutoff_at"],
                    _iso(instant),
                ),
            )
        if not warning_issued:
            return None
        return OperationRiskAdvisory(
            status="higher_risk",
            risk_level="elevated",
            message=(
                "דפוס היסטורי מאומת מצביע על סיכון גבוה מהרגיל לנסיעה הזו. "
                "זו אינה הודעת ביטול; מומלץ לבדוק מידע חי לפני היציאה."
            ),
            source_label="מודל היסטורי מבוקר",
            model_version=row["model_version"],
            source_cutoff_at=source_cutoff,
            exact_evidence_count=int(row["exact_evidence_count"]),
            route_evidence_count=int(row["route_evidence_count"]),
        )

    def review(
        self,
        activation_id: str,
        outcomes: tuple[JourneyResolution, ...],
        *,
        reviewed_at: datetime | None = None,
    ) -> ActivationReview:
        instant = _aware_utc(reviewed_at or datetime.now(UTC))
        with self._connect() as connection:
            activation = connection.execute(
                "SELECT * FROM operation_model_activations WHERE id = ?",
                (activation_id,),
            ).fetchone()
            if activation is None:
                raise PredictionActivationError("Prediction activation does not exist")
            if activation["state"] != "active":
                raise PredictionActivationError("Only an active model can be reviewed")
            rows = connection.execute(
                """
                SELECT * FROM operation_prediction_decisions
                WHERE activation_id = ? ORDER BY decided_at, id
                """,
                (activation_id,),
            ).fetchall()
            deduplicated: dict[str, sqlite3.Row] = {}
            for row in rows:
                existing = deduplicated.get(row["journey_key"])
                if existing is None or row["warning_issued"] > existing["warning_issued"]:
                    deduplicated[row["journey_key"]] = row
            mature_before = instant - timedelta(minutes=30)
            matured = [
                row
                for row in deduplicated.values()
                if _parse_iso(row["scheduled_at"]) <= mature_before
            ]
            outcome_by_journey = {item.journey_key: item for item in outcomes}
            labeled: list[tuple[sqlite3.Row, int]] = []
            for row in matured:
                label = _outcome_label(outcome_by_journey.get(row["journey_key"]))
                if label is not None:
                    labeled.append((row, label))
            metrics = _activation_metrics(matured, labeled)
            gates = _activation_gates(metrics, self.policy)
            ready = bool(
                gates["minimumMaturedDecisions"]
                and gates["minimumModelSignals"]
                and gates["minimumPublishedWarnings"]
            )
            emergency = bool(
                metrics["publishedFalsePositives"] >= self.policy.emergency_false_positives
                and metrics["publishedWarnings"] >= self.policy.minimum_published_warnings
            )
            quality_gate_names = (
                "minimumLabelCoverage",
                "minimumWarningPrecision",
                "minimumPublishedWarningPrecision",
                "maximumFalsePositiveRate",
                "maximumCalibrationError",
                "betterThanBaseBrier",
            )
            failed_quality = [name for name in quality_gate_names if not gates[name]]
            if emergency:
                status = "rolled_back"
                reason = "emergency_false_positive_circuit_breaker"
            elif ready and failed_quality:
                status = "rolled_back"
                reason = _snake_case(failed_quality[0])
            elif ready:
                status = "healthy"
                reason = "monitoring_gates_passed"
            else:
                status = "insufficient_data"
                reason = "monitoring_sample_incomplete"
            review_id = str(uuid4())
            connection.execute(
                """
                INSERT INTO operation_activation_reviews(
                  id, activation_id, metrics_json, gates_json, status,
                  reason_code, reviewed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    review_id,
                    activation_id,
                    json.dumps(metrics, sort_keys=True),
                    json.dumps(gates, sort_keys=True),
                    status,
                    reason,
                    _iso(instant),
                ),
            )
            if status == "rolled_back":
                connection.execute(
                    """
                    UPDATE operation_model_activations
                    SET state = 'rolled_back', reason_code = ?, deactivated_at = ?
                    WHERE id = ? AND state = 'active'
                    """,
                    (reason, _iso(instant), activation_id),
                )
        return ActivationReview(
            activation_id=activation_id,
            status=status,
            metrics=metrics,
            quality_gates=gates,
            reason_code=reason,
            reviewed_at=instant,
        )

    def export_activation_rows(self, *, limit: int = 1000) -> list[dict[str, Any]]:
        if limit not in range(1, 1001):
            raise ValueError("Activation export limit must be between 1 and 1000")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM operation_model_activations ORDER BY activated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "audit_id": row["audit_id"],
                "route_id": row["route_id"],
                "mode": row["mode"],
                "model_version": row["model_version"],
                "risk_threshold": row["risk_threshold"],
                "policy": json.loads(row["policy_json"]),
                "activation_metrics": json.loads(row["activation_metrics_json"]),
                "state": row["state"],
                "reason_code": row["reason_code"],
                "activated_at": row["activated_at"],
                "deactivated_at": row["deactivated_at"],
            }
            for row in rows
        ]

    def export_review_rows(self, *, limit: int = 1000) -> list[dict[str, Any]]:
        if limit not in range(1, 1001):
            raise ValueError("Activation review export limit must be between 1 and 1000")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM operation_activation_reviews ORDER BY reviewed_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "activation_id": row["activation_id"],
                "metrics": json.loads(row["metrics_json"]),
                "quality_gates": json.loads(row["gates_json"]),
                "status": row["status"],
                "reason_code": row["reason_code"],
                "reviewed_at": row["reviewed_at"],
            }
            for row in rows
        ]

    def export_decision_rows(self, *, limit: int = 5000) -> list[dict[str, Any]]:
        if limit not in range(1, 5001):
            raise ValueError("Activation decision export limit must be between 1 and 5000")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM operation_prediction_decisions ORDER BY decided_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "activation_id": row["activation_id"],
                "journey_key": row["journey_key"],
                "journey_point_id": row["journey_point_id"],
                "route_id": row["route_id"],
                "mode": row["mode"],
                "scheduled_at": row["scheduled_at"],
                "probability_not_operated": row["probability_not_operated"],
                "base_risk": row["base_risk"],
                "uncertainty": row["uncertainty"],
                "model_signal": bool(row["model_signal"]),
                "warning_issued": bool(row["warning_issued"]),
                "channel": row["channel"],
                "reason_code": row["reason_code"],
                "model_version": row["model_version"],
                "source_cutoff_at": row["source_cutoff_at"],
                "decided_at": row["decided_at"],
            }
            for row in rows
        ]

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS operation_model_activations(
                  id TEXT PRIMARY KEY,
                  audit_id TEXT NOT NULL,
                  route_id TEXT NOT NULL,
                  mode TEXT NOT NULL CHECK(mode IN ('bus','rail','light_rail')),
                  model_version TEXT NOT NULL,
                  risk_threshold REAL NOT NULL CHECK(risk_threshold > 0 AND risk_threshold < 1),
                  policy_json TEXT NOT NULL,
                  activation_metrics_json TEXT NOT NULL,
                  state TEXT NOT NULL CHECK(state IN ('active','rolled_back','retired')),
                  reason_code TEXT NOT NULL,
                  activated_at TEXT NOT NULL,
                  deactivated_at TEXT,
                  FOREIGN KEY(audit_id) REFERENCES operation_backtests(id)
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_model_per_route_mode
                  ON operation_model_activations(route_id, mode) WHERE state = 'active';
                CREATE TABLE IF NOT EXISTS operation_prediction_decisions(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  activation_id TEXT NOT NULL,
                  journey_key TEXT NOT NULL,
                  journey_point_id TEXT NOT NULL,
                  route_id TEXT NOT NULL,
                  mode TEXT NOT NULL,
                  scheduled_at TEXT NOT NULL,
                  probability_not_operated REAL NOT NULL,
                  base_risk REAL NOT NULL,
                  uncertainty REAL NOT NULL,
                  model_signal INTEGER NOT NULL CHECK(model_signal IN (0,1)),
                  warning_issued INTEGER NOT NULL CHECK(warning_issued IN (0,1)),
                  channel TEXT NOT NULL CHECK(channel IN ('api','nearby','push')),
                  reason_code TEXT NOT NULL,
                  model_version TEXT NOT NULL,
                  source_cutoff_at TEXT NOT NULL,
                  decided_at TEXT NOT NULL,
                  UNIQUE(activation_id, journey_key, channel, source_cutoff_at),
                  FOREIGN KEY(activation_id) REFERENCES operation_model_activations(id)
                );
                CREATE INDEX IF NOT EXISTS operation_prediction_decisions_review_idx
                  ON operation_prediction_decisions(activation_id, scheduled_at);
                CREATE TABLE IF NOT EXISTS operation_activation_reviews(
                  id TEXT PRIMARY KEY,
                  activation_id TEXT NOT NULL,
                  metrics_json TEXT NOT NULL,
                  gates_json TEXT NOT NULL,
                  status TEXT NOT NULL CHECK(status IN ('insufficient_data','healthy','rolled_back')),
                  reason_code TEXT NOT NULL,
                  reviewed_at TEXT NOT NULL,
                  FOREIGN KEY(activation_id) REFERENCES operation_model_activations(id)
                );
                """
            )

    def _connect(self):
        return sqlite_connection(
            self.path,
            timeout=10,
            row_factory=sqlite3.Row,
            pragmas=("PRAGMA foreign_keys=ON",),
        )


def _activation_metrics(
    matured: list[sqlite3.Row],
    labeled: list[tuple[sqlite3.Row, int]],
) -> dict[str, float | int | None]:
    labels = [label for _, label in labeled]
    probabilities = [float(row["probability_not_operated"]) for row, _ in labeled]
    base_probabilities = [float(row["base_risk"]) for row, _ in labeled]
    model_flags = [bool(row["model_signal"]) for row, _ in labeled]
    published_flags = [bool(row["warning_issued"]) for row, _ in labeled]
    positives = sum(labels)
    negatives = len(labels) - positives

    def flag_metrics(flags: list[bool]) -> tuple[int, int, int, float | None, float]:
        true_positive = sum(flag and label == 1 for flag, label in zip(flags, labels, strict=True))
        false_positive = sum(flag and label == 0 for flag, label in zip(flags, labels, strict=True))
        count = true_positive + false_positive
        precision = true_positive / count if count else None
        false_positive_rate = false_positive / negatives if negatives else 0
        return true_positive, false_positive, count, precision, false_positive_rate

    model_tp, model_fp, model_count, model_precision, false_positive_rate = flag_metrics(
        model_flags
    )
    published_tp, published_fp, published_count, published_precision, _ = flag_metrics(
        published_flags
    )
    return {
        "maturedDecisionCount": len(matured),
        "labeledDecisionCount": len(labeled),
        "labelCoverage": round(len(labeled) / len(matured), 6) if matured else 0,
        "resolvedNoShows": positives,
        "modelSignals": model_count,
        "modelTruePositives": model_tp,
        "modelFalsePositives": model_fp,
        "warningPrecision": _rounded(model_precision),
        "falsePositiveRate": round(false_positive_rate, 6),
        "publishedWarnings": published_count,
        "publishedTruePositives": published_tp,
        "publishedFalsePositives": published_fp,
        "publishedWarningPrecision": _rounded(published_precision),
        "brierScore": _rounded(_brier(probabilities, labels)),
        "baseBrierScore": _rounded(_brier(base_probabilities, labels)),
        "calibrationError": _rounded(_calibration_error(probabilities, labels)),
    }


def _activation_gates(
    metrics: dict[str, float | int | None], policy: ActivationPolicy
) -> dict[str, bool]:
    return {
        "minimumMaturedDecisions": metrics["maturedDecisionCount"]
        >= policy.minimum_matured_decisions,
        "minimumModelSignals": metrics["modelSignals"] >= policy.minimum_model_signals,
        "minimumPublishedWarnings": metrics["publishedWarnings"]
        >= policy.minimum_published_warnings,
        "minimumLabelCoverage": metrics["labelCoverage"] >= policy.minimum_label_coverage,
        "minimumWarningPrecision": metrics["warningPrecision"] is not None
        and metrics["warningPrecision"] >= policy.minimum_warning_precision,
        "minimumPublishedWarningPrecision": metrics["publishedWarningPrecision"] is not None
        and metrics["publishedWarningPrecision"] >= policy.minimum_warning_precision,
        "maximumFalsePositiveRate": metrics["falsePositiveRate"]
        <= policy.maximum_false_positive_rate,
        "maximumCalibrationError": metrics["calibrationError"] is not None
        and metrics["calibrationError"] <= policy.maximum_calibration_error,
        "betterThanBaseBrier": metrics["brierScore"] is not None
        and metrics["baseBrierScore"] is not None
        and metrics["brierScore"] < metrics["baseBrierScore"],
    }


def _decision_reason(
    evidence_status: str,
    *,
    model_signal: bool,
    lower_bound: float,
    threshold: float,
    stale: bool,
    expired: bool,
    current_evidence: bool,
    warning_issued: bool,
) -> str:
    if warning_issued:
        return "higher_risk_advisory"
    if evidence_status != "eligible":
        return "model_learning"
    if not model_signal:
        return "below_risk_threshold"
    if lower_bound < threshold:
        return "uncertainty_too_high"
    if stale:
        return "forecast_stale"
    if expired:
        return "journey_window_closed"
    if current_evidence:
        return "suppressed_by_current_evidence"
    return "model_abstained"


def _outcome_label(outcome: JourneyResolution | None) -> int | None:
    if outcome is None:
        return None
    if outcome.outcome == ResolvedOutcome.OPERATED:
        return 0
    if outcome.outcome in {
        ResolvedOutcome.OFFICIAL_CANCELLED,
        ResolvedOutcome.LIKELY_NOT_OPERATED,
    }:
        return 1
    return None


def _journey_key(journey_point_id: str) -> str:
    if not journey_point_id.startswith("jp:") or journey_point_id.count(":") < 3:
        raise ValueError("Unknown scheduled journey-point identifier")
    key, sequence = journey_point_id.rsplit(":", 1)
    if not key or not sequence.isdigit():
        raise ValueError("Unknown scheduled journey-point identifier")
    return key


def _activation_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "auditId": row["audit_id"],
        "routeId": row["route_id"],
        "mode": row["mode"],
        "modelVersion": row["model_version"],
        "riskThreshold": row["risk_threshold"],
        "state": row["state"],
        "reasonCode": row["reason_code"],
        "activatedAt": row["activated_at"],
        "deactivatedAt": row["deactivated_at"],
    }


def _calibration_error(probabilities: list[float], labels: list[int]) -> float | None:
    if not probabilities:
        return None
    bins: dict[int, list[tuple[float, int]]] = {}
    for probability, label in zip(probabilities, labels, strict=True):
        index = min(9, math.floor(probability * 10))
        bins.setdefault(index, []).append((probability, label))
    total = len(probabilities)
    return sum(
        abs(
            sum(probability for probability, _ in items) / len(items)
            - sum(label for _, label in items) / len(items)
        )
        * len(items)
        / total
        for items in bins.values()
    )


def _brier(probabilities: list[float], labels: list[int]) -> float | None:
    if not probabilities:
        return None
    return sum(
        (probability - label) ** 2
        for probability, label in zip(probabilities, labels, strict=True)
    ) / len(probabilities)


def _rounded(value: float | None) -> float | None:
    return round(value, 6) if value is not None else None


def _snake_case(value: str) -> str:
    output = []
    for character in value:
        if character.isupper():
            output.extend(("_", character.lower()))
        else:
            output.append(character)
    return "monitoring_gate_failed_" + "".join(output).lstrip("_")


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return _aware_utc(value).isoformat()


def _parse_iso(value: str) -> datetime:
    return _aware_utc(datetime.fromisoformat(value))
