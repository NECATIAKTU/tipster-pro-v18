"""OLYMPUS LAB - Permanent champions archive."""

import json
import os
import hashlib
import tempfile

from datetime import datetime, timezone

from .config import ARCHIVE_DIR, TIMEZONE


CHAMPIONS_FILE = (
    ARCHIVE_DIR / "champions.json"
)


def load_champions():
    if not CHAMPIONS_FILE.exists():
        return {}

    with CHAMPIONS_FILE.open(
        "r", encoding="utf-8"
    ) as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError("Invalid champions archive")

    return data


def save_champions(data):
    ARCHIVE_DIR.mkdir(
        parents=True, exist_ok=True
    )

    fd, temporary = tempfile.mkstemp(
        dir=ARCHIVE_DIR,
        suffix=".tmp",
    )

    try:
        with os.fdopen(
            fd, "w", encoding="utf-8"
        ) as f:
            json.dump(
                data,
                f,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )

            f.flush()
            os.fsync(f.fileno())

        os.replace(
            temporary, CHAMPIONS_FILE
        )

    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def archive_champions(history, league):
    if not league.get("common_matches"):
        return False

    now = datetime.now(timezone.utc)
    local = now.astimezone(TIMEZONE)

    year, week, _ = local.isocalendar()

    period = f"{year}-W{week:02d}"

    snapshot = {
        "period": period,
        "start_date": league.get("start_date"),
        "end_date": league.get("end_date"),
        "common_matches": league["common_matches"],
        "overall_champions": league[
            "overall_champions"
        ],
        "score_champions": league[
            "score_champions"
        ],
        "overall_ranking": league[
            "overall_ranking"
        ],
        "score_league": league[
            "score_league"
        ],
        "category_leagues": league[
            "category_leagues"
        ],
    }

    payload = json.dumps(
        snapshot,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
    )

    fingerprint = hashlib.sha256(
        payload.encode("utf-8")
    ).hexdigest()

    key = period + "|" + fingerprint

    if key in history:
        return False

    snapshot["recorded_at"] = now.isoformat()

    history[key] = snapshot

    return True


def build_champions_report(history):
    records = sorted(
        history.values(),
        key=lambda r: r["recorded_at"],
        reverse=True,
    )

    return {
        "center": "SAMPIYONLAR ARSIVI",
        "total_records": len(records),
        "records": records,
        "status": (
            "ACTIVE" if records
            else "WAITING_FOR_RESULTS"
        ),
    }
