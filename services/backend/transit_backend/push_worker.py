import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from .alert_store import AlertStore, DueJourneyAlert
from .config import get_settings
from .prediction_activation import (
    ActivationPolicy,
    OperationRiskAdvisory,
    PredictionActivationStore,
)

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
) -> tuple[PushDelivery, ...]:
    instant = now or datetime.now(UTC)
    alerts = store.due(now=instant)
    advisories: dict[str, OperationRiskAdvisory] = {}
    if prediction_store is not None:
        statuses = current_statuses or {}
        for alert in alerts:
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
    deliveries = client.send(alerts, advisories=advisories)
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
    while True:
        try:
            deliveries = deliver_due_alerts(
                store,
                client,
                prediction_store=prediction_store,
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
