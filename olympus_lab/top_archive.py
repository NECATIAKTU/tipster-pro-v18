"""OLYMPUS LAB - Permanent TOP list archive."""

import json
import os
import hashlib
import tempfile

from datetime import datetime, timezone

from .config import ARCHIVE_DIR, TIMEZONE


TOP_ARCHIVE_FILE = (
    ARCHIVE_DIR / "top_history.json"
)


def load_top_archive():
    if not TOP_ARCHIVE_FILE.exists():
        return {}

    with TOP_ARCHIVE_FILE.open(
        "r", encoding="utf-8"
    ) as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError("Invalid TOP archive")

    return data


def save_top_archive(data):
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
            temporary, TOP_ARCHIVE_FILE
        )

    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def archive_top_lists(history, top_lists):
    now = datetime.now(timezone.utc)
    local = now.astimezone(TIMEZONE)
    year, week, _ = local.isocalendar()

    added = 0

    for engine, groups in top_lists.items():
        for name, group in groups.items():
            predictions = group["predictions"]

            if not predictions:
                continue

            payload = json.dumps(
                predictions,
                sort_keys=True,
                ensure_ascii=False,
                allow_nan=False,
            )

            fingerprint = hashlib.sha256(
                payload.encode("utf-8")
            ).hexdigest()

            period = (
                f"{year}-W{week:02d}"
                if name in (
                    "TOP20", "TOP20_MIX"
                )
                else local.date().isoformat()
            )

            key = (
                f"{engine}|{name}|"
                f"{period}|{fingerprint}"
            )

            if key in history:
                continue

            history[key] = {
                "engine": engine,
                "list_name": name,
                "period": period,
                "created_at": now.isoformat(),
                "requested": group["requested"],
                "predictions": json.loads(payload),
            }

            added += 1

    return added


def settle_top_lists(history, archive):
    completed = 0

    for group in history.values():
        results = []

        for row in group["predictions"]:
            key = (
                row["match_id"]
                + "|"
                + group["engine"]
            )

            record = archive.get(key, {})

            result = record.get(
                "goal_results", {}
            ).get(
                str(row["line"]),
                "BEKLIYOR",
            )

            results.append({
                "match_id": row["match_id"],
                "line": row["line"],
                "result": result,
                "actual_score": record.get(
                    "actual_score"
                ),
            })

        correct = sum(
            r["result"] == "DOGRU"
            for r in results
        )

        wrong = sum(
            r["result"] == "YANLIS"
            for r in results
        )

        pending = len(results) - correct - wrong
        total = correct + wrong

        group["results"] = results
        group["correct"] = correct
        group["wrong"] = wrong
        group["pending"] = pending

        group["accuracy"] = (
            round(100 * correct / total, 2)
            if total else None
        )

        group["status"] = (
            "TAMAMLANDI"
            if pending == 0
            else "BEKLIYOR"
        )

        if pending == 0:
            completed += 1

    return completed
