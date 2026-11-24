"""Format one of the three launch watch summaries from aggregate counts."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

CLOUD_FIELDS = (
    "alb_requests",
    "alb_target_5xx",
    "cloudwatch_alarm_transitions",
    "engine_timeouts",
)
DATABASE_FIELDS = (
    "application_alerts",
    "shopify_drift_opened",
    "shopify_sync_completed",
    "ai_ready",
    "ai_failed",
    "ai_timed_out",
    "ai_in_progress",
)


def boundary(value):
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() is None or "T" not in value:
            raise ValueError
        return parsed.astimezone(UTC)
    except (ValueError, OverflowError) as error:
        raise argparse.ArgumentTypeError(
            "Use an ISO timestamp with a timezone"
        ) from error


def load_counts(path, fields):
    if path is None:
        return dict.fromkeys(fields)
    try:
        values = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise ValueError("Could not read the aggregate counts file") from error
    if not isinstance(values, dict) or values.keys() - set(fields):
        raise ValueError("Counts file contains unsupported fields")
    if any(
        value is not None and (type(value) is not int or value < 0)
        for value in values.values()
    ):
        raise ValueError("Counts must be nonnegative integers or null")
    return {key: values.get(key) for key in fields}


def ratio(numerator, denominator):
    if numerator is None or denominator is None:
        return None
    if numerator > denominator:
        raise ValueError("A rate numerator exceeds its denominator")
    return round(100 * numerator / denominator, 4) if denominator else None


def summarize(start, day, cloud, database):
    first = start + timedelta(days=day - 1)
    last = first + timedelta(days=1)
    ai_counts = [database[key] for key in ("ai_ready", "ai_failed", "ai_timed_out")]
    attempted = sum(ai_counts) if None not in ai_counts else None
    fallback = database["ai_failed"]
    timed_out = database["ai_timed_out"]
    if fallback is not None and timed_out is not None:
        fallback += timed_out
    else:
        fallback = None
    return {
        "day": day,
        "from_utc": first.isoformat(),
        "to_utc_exclusive": last.isoformat(),
        **cloud,
        **database,
        "alb_target_5xx_pct": ratio(cloud["alb_target_5xx"], cloud["alb_requests"]),
        "ai_finished_attempts": attempted,
        "ai_fallbacks": fallback,
        "ai_fallback_pct": ratio(fallback, attempted),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--released-at", type=boundary, required=True)
    parser.add_argument("--day", type=int, choices=(1, 2, 3), required=True)
    parser.add_argument("--cloud-counts", type=Path)
    parser.add_argument("--database-counts", type=Path)
    args = parser.parse_args()
    try:
        report = summarize(
            args.released_at,
            args.day,
            load_counts(args.cloud_counts, CLOUD_FIELDS),
            load_counts(args.database_counts, DATABASE_FIELDS),
        )
    except (ValueError, OverflowError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
