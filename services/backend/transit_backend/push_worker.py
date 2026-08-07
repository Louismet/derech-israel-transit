import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime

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
LOGGER = logging.getLogger("derech.push-alerts")


@dataclass(frozen=True)
class PushDelivery:
    alert_id: str
    accepted: bool
    code: str | None = None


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
        return tuple(
            PushDelivery(
                alert_id=alert.id,
                accepted=ticket.get("status") == "ok",
                code=(ticket.get("details") or {}).get("error") or ticket.get("message"),
            )
            for alert, ticket in zip(alerts, tickets, strict=True)
        )


def deliver_due_alerts(
    store: AlertStore,
    client: ExpoPushClient,
    *,
    now: datetime | None = None,
    prediction_store: PredictionActivationStore | None = None,
    current_statuses: dict[str, str] | None = None,
    alerts: tuple[DueJourneyAlert, ...] | None = None,
) -> tuple[PushDelivery, ...]:
    instant = now or datetime.now(UTC)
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
    deliveries = client.send(due_alerts, advisories=advisories)
    for delivery in deliveries:
        if delivery.accepted:
            store.mark_sent(delivery.alert_id, sent_at=instant)
        else:
            store.mark_failed(
                delivery.alert_id,
                failed_at=instant,
                failure_code=delivery.code or "PushRejected",
            )
    return deliveries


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
    while True:
        try:
            instant = datetime.now(UTC)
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
        time.sleep(settings.alert_worker_interval_seconds)


def _push_payload(
    alert: DueJourneyAlert,
    advisory: OperationRiskAdvisory | None,
) -> dict[str, object]:
    data = {
        "journeyPointId": alert.journey_point_id,
        "url": "derech:///",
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
        "data": data,
    }


if __name__ == "__main__":  # pragma: no cover
    main()
