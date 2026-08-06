import argparse
import json
from dataclasses import asdict
from datetime import datetime

from .accountability import OutcomeStore
from .config import get_settings
from .prediction_shadow import PredictionAuditStore, time_split_backtest


def main() -> None:  # pragma: no cover - exercised as an installed operations command
    parser = argparse.ArgumentParser(
        description="Run a strictly time-split historical operation-risk backtest"
    )
    parser.add_argument("--start", required=True, type=datetime.fromisoformat)
    parser.add_argument("--end", required=True, type=datetime.fromisoformat)
    args = parser.parse_args()
    if args.start.utcoffset() is None or args.end.utcoffset() is None:
        parser.error("--start and --end must include UTC offsets")
    if args.end <= args.start:
        parser.error("--end must be after --start")
    settings = get_settings()
    if not settings.outcome_store_path.exists():
        parser.error("The accountability outcome store does not exist")
    outcomes = OutcomeStore(settings.outcome_store_path).latest(args.start, args.end)
    result = time_split_backtest(outcomes)
    audit_id = PredictionAuditStore(settings.prediction_audit_path).save(result)
    print(json.dumps({"auditId": audit_id, **asdict(result)}, ensure_ascii=False))


if __name__ == "__main__":  # pragma: no cover
    main()
