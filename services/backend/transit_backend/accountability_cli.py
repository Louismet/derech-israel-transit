import argparse
import json
from dataclasses import asdict
from datetime import datetime

from .accountability_runtime import build_accountability_pipeline
from .config import get_settings


def main() -> None:  # pragma: no cover - exercised as an installed operations command
    parser = argparse.ArgumentParser(description="Resolve scheduled journeys into audited outcomes")
    parser.add_argument("--start", required=True, type=datetime.fromisoformat)
    parser.add_argument("--end", required=True, type=datetime.fromisoformat)
    args = parser.parse_args()
    if args.start.utcoffset() is None or args.end.utcoffset() is None:
        parser.error("--start and --end must include UTC offsets")
    settings = get_settings()
    run = build_accountability_pipeline(settings).resolve_window(args.start, args.end)
    print(json.dumps(asdict(run), ensure_ascii=False, default=str))


if __name__ == "__main__":  # pragma: no cover
    main()
