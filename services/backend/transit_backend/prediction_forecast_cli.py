import argparse
import json
from datetime import UTC, datetime, timedelta

from .accountability import OutcomeStore
from .config import get_settings
from .prediction_forecast import save_prediction_forecast
from .prediction_shadow import PredictionAuditStore
from .schedule_index import INDEX_FILE, ScheduleIndex


def main() -> None:  # pragma: no cover - exercised as an installed operations command
    parser = argparse.ArgumentParser(
        description="Generate non-public operation-risk predictions for a future window"
    )
    parser.add_argument("--history-start", required=True, type=datetime.fromisoformat)
    parser.add_argument("--target-start", required=True, type=datetime.fromisoformat)
    parser.add_argument("--target-end", required=True, type=datetime.fromisoformat)
    parser.add_argument("--cutoff", type=datetime.fromisoformat)
    args = parser.parse_args()
    values = (args.history_start, args.target_start, args.target_end, args.cutoff)
    if any(value is not None and value.utcoffset() is None for value in values):
        parser.error("All timestamps must include UTC offsets")
    cutoff = args.cutoff or datetime.now(UTC)
    if not args.history_start < cutoff <= args.target_start < args.target_end:
        parser.error("Expected history-start < cutoff <= target-start < target-end")
    if args.target_end - args.target_start > timedelta(hours=24):
        parser.error("Prediction target windows may not exceed 24 hours")
    settings = get_settings()
    index_path = settings.gtfs_data_dir / INDEX_FILE
    if not settings.outcome_store_path.exists() or not index_path.exists():
        parser.error("Outcome history and the schedule index are required")
    history = OutcomeStore(settings.outcome_store_path).latest(args.history_start, cutoff)
    occurrences = tuple(
        ScheduleIndex(index_path).journey_occurrences(args.target_start, args.target_end)
    )
    run = save_prediction_forecast(
        history,
        occurrences,
        PredictionAuditStore(settings.prediction_audit_path),
        cutoff=cutoff,
    )
    print(
        json.dumps(
            {
                "targetCount": run.target_count,
                "savedCount": run.saved_count,
                "statusCounts": run.status_counts,
                "maximumHistoricalRisk": run.maximum_historical_risk,
                "publicationStatus": "shadow_only",
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":  # pragma: no cover
    main()
