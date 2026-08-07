import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import httpx

from .alert_store import AlertStore, DueJourneyAlert
from .config import get_settings
from .live_overlay import apply_siri_overlay
from .prediction_activation import (
    ActivationPolicy,
    OperationRiskAdvisory,
    PredictionActivationStore,
)
from .schedule_index import INDEX_FILE, POINT_PREFIX, ScheduleIndex
from .siri import SiriClient, SiriGateway
from .siri_store import SiriAuditStore

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
EXPO_RECEIPTS_URL = "https://exp.host/--/api/v2/push/getReceipts"
LOGGER = logging.getLogger("derech.push-alerts")
JOURNEY_ALERT_CHANNEL_ID = "journey-alerts"


@dataclass(frozen=True)
class PushDelivery:
    alert_id: str
    accepted: bool
    code: str | None = None
    ticket_id: str | None = None


@dataclass(frozen=True)
class PushReceipt:
    ticket_id: str
    accepted: bool
    code: str | None = None


@dataclass(frozen=True)
class PushReceiptRun:
    requested: int
    provider_accepted: int
    provider_rejected: int
    deferred: int
    missing: int
    invalidated_alerts: int


class ExpoPushClient:
    def __init__(
        self,
        *,
        access_token: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        self.client = httpx.Client(headers=headers, timeout=20, transport=transport)

    def send(
        self,
        alerts: tuple[DueJourneyAlert, ...],
        *,
        advisories: dict[str, OperationRiskAdvisory] | None = None,
    ) -> tuple[PushDelivery, ...]:
        if not alerts:
            return ()
        risk_by_alert = advisories or {}
        response = self.client.post(
            EXPO_PUSH_URL,
            json=[_push_payload(alert, risk_by_alert.get(alert.id)) for alert in alerts],
        )
        response.raise_for_status()
        tickets = response.json().get("data")
        if not isinstance(tickets, list) or len(tickets) != len(alerts):
            raise RuntimeError("Expo returned an invalid push ticket batch")
        if not all(isinstance(ticket, dict) for ticket in tickets):
            raise RuntimeError("Expo returned an invalid push ticket")
        deliveries = []
        for alert, ticket in zip(alerts, tickets, strict=True):
            ticket_id = ticket.get("id")
            accepted = bool(
                ticket.get("status") == "ok"
                and isinstance(ticket_id, str)
                and 0 < len(ticket_id.strip()) <= 200
            )
            deliveries.append(
                PushDelivery(
                    alert_id=alert.id,
                    accepted=accepted,
                    code=_provider_error_code(
                        ticket,
                        fallback=(
                            "MissingTicketId" if ticket.get("status") == "ok" else "PushRejected"
                        ),
                    ),
                    ticket_id=ticket_id if accepted else None,
                )
            )
        return tuple(deliveries)

    def get_receipts(self, ticket_ids: tuple[str, ...]) -> dict[str, PushReceipt]:
        if not ticket_ids:
            return {}
        if len(ticket_ids) > 1000:
            raise ValueError("Expo accepts at most 1000 push receipt identifiers")
        response = self.client.post(EXPO_RECEIPTS_URL, json={"ids": list(ticket_ids)})
        response.raise_for_status()
        data = response.json().get("data")
        if not isinstance(data, dict):
            raise TypeError("Expo returned an invalid push receipt batch")
        receipts: dict[str, PushReceipt] = {}
        for ticket_id in ticket_ids:
            receipt = data.get(ticket_id)
            if receipt is None:
                continue
            if not isinstance(receipt, dict) or receipt.get("status") not in {"ok", "error"}:
                raise TypeError("Expo returned an invalid push receipt")
            receipts[ticket_id] = PushReceipt(
                ticket_id=ticket_id,
                accepted=receipt["status"] == "ok",
                code=_provider_error_code(
                    receipt,
                    fallback=(
                        "ProviderRejected" if receipt["status"] == "error" else None
                    ),
                ),
            )
        return receipts


def deliver_due_alerts(
    store: AlertStore,
    client: ExpoPushClient,
    *,
    now: datetime | None = None,
    prediction_store: PredictionActivationStore | None = None,
    current_statuses: dict[str, str] | None = None,
    alerts: tuple[DueJourneyAlert, ...] | None = None,
) -> tuple[PushDelivery, ...]:
    instant = _aware_utc(now or datetime.now(UTC))
    due_alerts = alerts if alerts is not None else store.due(now=instant)
    advisories: dict[str, OperationRiskAdvisory] = {}
    if prediction_store is not None:
        statuses = current_statuses or {}
        for alert in due_alerts:
            try:
                advisory = prediction_store.advisory_for_journey_point(
                    alert.journey_point_id,
                    now=instant,
                    channel="push",
                    current_status=statuses.get(
                        alert.journey_point_id,
                        "data_unavailable",
                    ),
                )
            except Exception:
                LOGGER.exception("prediction_advisory_failed")
                advisory = None
            if advisory is not None:
                advisories[alert.id] = advisory
    try:
        deliveries = client.send(due_alerts, advisories=advisories)
    except Exception as error:
        retryable, code = _delivery_error_policy(error)
        for alert in due_alerts:
            if retryable:
                store.defer_delivery(
                    alert.id,
                    attempted_at=instant,
                    next_attempt_at=instant
                    + _delivery_retry_delay(alert.delivery_attempt_count),
                    failure_code=code,
                )
            else:
                store.mark_failed(
                    alert.id,
                    failed_at=instant,
                    failure_code=code,
                )
        raise
    for delivery in deliveries:
        if delivery.accepted and delivery.ticket_id:
            store.record_push_accepted(
                delivery.alert_id,
                delivery.ticket_id,
                accepted_at=instant,
            )
        else:
            store.mark_failed(
                delivery.alert_id,
                failed_at=instant,
                failure_code=delivery.code or "PushRejected",
            )
    return deliveries


def reconcile_due_push_receipts(
    store: AlertStore,
    client: ExpoPushClient,
    *,
    now: datetime | None = None,
) -> PushReceiptRun:
    instant = _aware_utc(now or datetime.now(UTC))
    candidates = store.due_push_receipts(now=instant)
    if not candidates:
        return PushReceiptRun(0, 0, 0, 0, 0, 0)
    try:
        receipts = client.get_receipts(tuple(item.ticket_id for item in candidates))
    except Exception:
        for candidate in candidates:
            store.defer_push_receipt(
                candidate.ticket_id,
                checked_at=instant,
                next_check_at=instant
                + _receipt_retry_delay(candidate.attempt_count, base_minutes=5),
                error_code="ReceiptRequestFailed",
            )
        raise
    accepted = rejected = deferred = missing = invalidated = 0
    for candidate in candidates:
        receipt = receipts.get(candidate.ticket_id)
        if receipt is not None:
            status = "provider_accepted" if receipt.accepted else "provider_rejected"
            invalidated += store.resolve_push_receipt(
                candidate.ticket_id,
                status=status,
                checked_at=instant,
                error_code=receipt.code or (None if receipt.accepted else "ProviderRejected"),
            )
            accepted += int(receipt.accepted)
            rejected += int(not receipt.accepted)
        elif instant >= candidate.receipt_expires_at:
            store.resolve_push_receipt(
                candidate.ticket_id,
                status="missing",
                checked_at=instant,
                error_code="ReceiptMissingAfter23Hours",
            )
            missing += 1
        else:
            store.defer_push_receipt(
                candidate.ticket_id,
                checked_at=instant,
                next_check_at=min(
                    candidate.receipt_expires_at,
                    instant
                    + _receipt_retry_delay(candidate.attempt_count, base_minutes=15),
                ),
            )
            deferred += 1
    return PushReceiptRun(
        requested=len(candidates),
        provider_accepted=accepted,
        provider_rejected=rejected,
        deferred=deferred,
        missing=missing,
        invalidated_alerts=invalidated,
    )


async def resolve_current_statuses(
    alerts: tuple[DueJourneyAlert, ...],
    schedule_index: ScheduleIndex,
    siri_gateway: SiriGateway,
    *,
    now: datetime,
) -> dict[str, str]:
    points_by_id: dict[str, dict[str, object]] = {}
    for alert in alerts:
        context = schedule_index.journey_point_context(alert.journey_point_id)
        if context is None:
            continue
        point_id = f"{POINT_PREFIX}{context.stop_id}"
        point = points_by_id.setdefault(
            point_id,
            {
                "id": point_id,
                "arrivals": [],
            },
        )
        point["arrivals"].append(
            {
                "journeyPointId": alert.journey_point_id,
                "tripRef": context.trip_id,
                "line": context.route_label or alert.route_label,
                "scheduledAt": context.scheduled_at.isoformat(),
                "expectedAt": context.scheduled_at.isoformat(),
                "status": "scheduled_only",
                "feedHealth": "healthy",
                "sourceLabel": "לוח זמנים רשמי",
            }
        )
    if not points_by_id:
        return {}
    monitoring_refs = schedule_index.monitoring_refs(points_by_id)
    if not monitoring_refs:
        return {}
    live = await siri_gateway.get(monitoring_refs.values())
    overlaid = apply_siri_overlay(
        list(points_by_id.values()),
        monitoring_refs,
        live,
        now=now,
    )
    return {
        arrival["journeyPointId"]: arrival["status"]
        for point in overlaid
        for arrival in point["arrivals"]
    }


def main() -> None:  # pragma: no cover - long-running operations entry point
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    if not settings.alerts_configured:
        raise SystemExit("Journey alert encryption and actor-hash secrets are not configured")
    store = AlertStore(
        settings.alert_store_path,
        actor_hash_key=settings.alert_actor_hash_key or "",
        push_token_encryption_key=settings.push_token_encryption_key or "",
        maximum_active_alerts=settings.alert_maximum_active_per_device,
        record_retention_days=settings.alert_record_retention_days,
    )
    client = ExpoPushClient(access_token=settings.expo_access_token)
    prediction_store = (
        PredictionActivationStore(
            settings.prediction_audit_path,
            policy=ActivationPolicy(
                maximum_forecast_age_hours=settings.prediction_maximum_forecast_age_hours
            ),
        )
        if settings.prediction_activation_configured
        else None
    )
    index_path = settings.gtfs_data_dir / INDEX_FILE
    schedule_index = ScheduleIndex(index_path) if index_path.exists() else None
    siri_gateway = (
        SiriGateway(
            SiriClient(
                settings.mot_siri_url or "",
                settings.mot_siri_access_key or "",
                timeout_seconds=settings.siri_timeout_seconds,
            ),
            sink=SiriAuditStore(
                settings.siri_audit_path,
                raw_encryption_key=settings.siri_raw_encryption_key,
                raw_retention_days=settings.raw_retention_days,
            ),
            cache_seconds=settings.siri_cache_seconds,
            maximum_source_age_seconds=settings.siri_max_source_age_seconds,
        )
        if prediction_store is not None
        and schedule_index is not None
        and settings.siri_enabled
        and settings.siri_configured
        else None
    )
    retention_due_at = datetime.min.replace(tzinfo=UTC)
    delivery_expiry_due_at = datetime.min.replace(tzinfo=UTC)
    while True:
        instant = datetime.now(UTC)
        if instant >= delivery_expiry_due_at:
            try:
                expired_deliveries = store.expire_delivery_windows(now=instant)
                if expired_deliveries:
                    LOGGER.warning(
                        "push_alert_delivery_window_expired count=%s",
                        expired_deliveries,
                    )
            except Exception:
                LOGGER.exception("push_alert_delivery_expiry_failed")
            finally:
                delivery_expiry_due_at = instant + timedelta(minutes=1)
        try:
            alerts = store.due(now=instant)
            statuses: dict[str, str] = {}
            if alerts and schedule_index is not None and siri_gateway is not None:
                try:
                    statuses = asyncio.run(
                        resolve_current_statuses(
                            alerts,
                            schedule_index,
                            siri_gateway,
                            now=instant,
                        )
                    )
                except Exception:
                    LOGGER.exception("push_alert_live_status_check_failed")
            deliveries = deliver_due_alerts(
                store,
                client,
                now=instant,
                prediction_store=prediction_store,
                current_statuses=statuses,
                alerts=alerts,
            )
            if deliveries:
                LOGGER.info("push_alert_batch count=%s", len(deliveries))
        except Exception:
            LOGGER.exception("push_alert_batch_failed")
        try:
            receipt_run = reconcile_due_push_receipts(store, client, now=instant)
            if receipt_run.requested:
                LOGGER.info("push_receipt_batch %s", receipt_run)
        except Exception:
            LOGGER.exception("push_receipt_batch_failed")
        if instant >= retention_due_at:
            try:
                removed_alerts, removed_receipts = store.purge_expired(now=instant)
                if removed_alerts or removed_receipts:
                    LOGGER.info(
                        "push_alert_retention removed_alerts=%s removed_receipts=%s",
                        removed_alerts,
                        removed_receipts,
                    )
            except Exception:
                LOGGER.exception("push_alert_retention_failed")
            finally:
                retention_due_at = instant + timedelta(hours=1)
        time.sleep(settings.alert_worker_interval_seconds)


def _push_payload(
    alert: DueJourneyAlert,
    advisory: OperationRiskAdvisory | None,
) -> dict[str, object]:
    data = {
        "kind": "journey_point",
        "journeyPointId": alert.journey_point_id,
        "url": (
            "derech:///(tabs)/(report)?journeyPointId="
            f"{quote(alert.journey_point_id, safe='')}"
        ),
    }
    if advisory is None:
        title = f"דרך · קו {alert.route_label} מתקרב"
        body = f"הגיע הזמן להתכונן לעלייה בתחנת {alert.stop_name}."
    else:
        title = f"דרך · כדאי לבדוק את קו {alert.route_label}"
        body = (
            "זוהה סיכון היסטורי גבוה מהרגיל לנסיעה. "
            "זו אינה הודעת ביטול; בדקו מידע חי לפני היציאה."
        )
        data["riskStatus"] = advisory.status
    return {
        "to": alert.push_token,
        "title": title,
        "body": body,
        "sound": "default",
        "channelId": JOURNEY_ALERT_CHANNEL_ID,
        "data": data,
    }


def _receipt_retry_delay(attempt_count: int, *, base_minutes: int) -> timedelta:
    exponent = min(max(0, attempt_count), 4)
    return timedelta(minutes=min(120, base_minutes * (2**exponent)))


def _delivery_retry_delay(attempt_count: int) -> timedelta:
    exponent = min(max(0, attempt_count), 5)
    return timedelta(seconds=min(900, 30 * (2**exponent)))


def _delivery_error_policy(error: Exception) -> tuple[bool, str]:
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        return status == 429 or status >= 500, f"PushHttp{status}"
    if isinstance(error, httpx.TransportError):
        return True, "PushNetworkError"
    return True, "PushProtocolError"


def _provider_error_code(
    payload: dict[str, object],
    *,
    fallback: str | None,
) -> str | None:
    details = payload.get("details")
    error = details.get("error") if isinstance(details, dict) else None
    return error if isinstance(error, str) and error else fallback


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


if __name__ == "__main__":  # pragma: no cover
    main()
