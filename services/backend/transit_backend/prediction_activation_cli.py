import argparse
import json
from dataclasses import asdict
from datetime import UTC, datetime

from .accountability import OutcomeStore
from .config import get_settings
from .prediction_activation import ActivationPolicy, PredictionActivationStore


def main() -> None:  # pragma: no cover - exercised as an installed operations command
    parser = argparse.ArgumentParser(
        description="Activate and inspect route-level operation-risk advisories"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    activate = subparsers.add_parser("activate")
    activate.add_argument("--route", required=True)
    activate.add_argument("--mode", required=True, choices=("bus", "rail", "light_rail"))
    activate.add_argument("--audit-id")
    subparsers.add_parser("status")
    review = subparsers.add_parser("review")
    review.add_argument("--activation-id")
    review.add_argument("--at", type=datetime.fromisoformat)
    args = parser.parse_args()

    settings = get_settings()
    if not settings.prediction_activation_configured:
        parser.error(
            "prediction activation requires its explicit flag and existing audit/outcome stores"
        )
    store = PredictionActivationStore(
        settings.prediction_audit_path,
        policy=ActivationPolicy(
            maximum_forecast_age_hours=settings.prediction_maximum_forecast_age_hours
        ),
    )

    if args.command == "activate":
        result = store.activate(args.route, args.mode, audit_id=args.audit_id)
    elif args.command == "status":
        result = {"active": store.active_activations()}
    else:
        instant = args.at or datetime.now(UTC)
        if instant.utcoffset() is None:
            parser.error("--at must include a UTC offset")
        outcome_store = OutcomeStore(settings.outcome_store_path)
        active = store.active_activations()
        if args.activation_id:
            active = tuple(item for item in active if item["id"] == args.activation_id)
            if not active:
                parser.error("the requested activation is not active")
        reviews = []
        for activation in active:
            outcomes = outcome_store.latest(
                datetime.fromisoformat(activation["activatedAt"]),
                instant,
                route_id=activation["routeId"],
            )
            reviews.append(
                asdict(store.review(activation["id"], outcomes, reviewed_at=instant))
            )
        result = {"reviews": reviews}
    print(json.dumps(result, ensure_ascii=False, default=str))


if __name__ == "__main__":  # pragma: no cover
    main()
