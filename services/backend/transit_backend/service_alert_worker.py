import asyncio
import logging

from .config import Settings, get_settings
from .service_alert_store import ServiceAlertStore
from .service_alerts import ServiceAlertResult, ServiceAlertsClient, ServiceAlertsGateway

LOGGER = logging.getLogger("derech.service-alerts")


def build_gateway(settings: Settings) -> ServiceAlertsGateway:
    if not settings.service_alerts_configured:
        raise ValueError("Service Alerts must be enabled with an HTTPS Ministry endpoint")
    store = ServiceAlertStore(
        settings.service_alerts_store_path,
        retention_days=settings.service_alerts_retention_days,
    )
    return ServiceAlertsGateway(
        ServiceAlertsClient(
            settings.mot_service_alerts_url or "",
            timeout_seconds=settings.service_alerts_timeout_seconds,
        ),
        sink=store,
        minimum_request_interval_seconds=(
            settings.service_alerts_minimum_request_interval_seconds
        ),
        maximum_source_age_seconds=settings.service_alerts_maximum_source_age_seconds,
    )


async def run_once(gateway: ServiceAlertsGateway) -> ServiceAlertResult:
    return await gateway.get()


async def run_forever(settings: Settings) -> None:
    gateway = build_gateway(settings)
    while True:
        result = await run_once(gateway)
        if result.snapshot is None:
            LOGGER.warning("service_alert_refresh_failed code=%s", result.error_code)
        else:
            LOGGER.info(
                "service_alert_refresh health=%s alerts=%d hash=%s",
                result.health,
                len(result.snapshot.alerts),
                result.snapshot.payload_hash[:16],
            )
        await asyncio.sleep(settings.service_alerts_minimum_request_interval_seconds)


def main() -> None:  # pragma: no cover - long-running operations entry point
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    if not settings.service_alerts_configured:
        raise SystemExit(
            "SERVICE_ALERTS_ENABLED and the Ministry HTTPS endpoint must be configured"
        )
    asyncio.run(run_forever(settings))


if __name__ == "__main__":  # pragma: no cover
    main()
