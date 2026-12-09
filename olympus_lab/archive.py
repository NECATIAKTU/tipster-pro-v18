"""OLYMPUS LAB - Permanent prediction archive."""

import json
import os
import tempfile

from datetime import datetime, timezone

from .config import ARCHIVE_DIR, GOAL_LINES
from .health import check_prediction

ARCHIVE_FILE = ARCHIVE_DIR / "predictions.json"


def load_archive():
    if not ARCHIVE_FILE.exists():
        return {}

    with ARCHIVE_FILE.open(
        "r", encoding="utf-8"
    ) as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError("Invalid archive")

    return data


def save_archive(archive):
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
                archive,
                f,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )

            f.flush()
            os.fsync(f.fileno())

        os.replace(
            temporary, ARCHIVE_FILE
        )

    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def lock_predictions(archive, results):
    added = 0
    preserved = 0
    rejected = 0

    for result in results:
        match = result["match"]

        kickoff = datetime.fromisoformat(
            match["kickoff"]
        )

        if kickoff.tzinfo is None:
            rejected += len(
                result["predictions"]
            )
            continue

        for engine, prediction in (
            result["predictions"].items()
        ):
            now = datetime.now(timezone.utc)

            if kickoff <= now:
                rejected += 1
                continue

            key = match["id"] + "|" + engine

            if key in archive:
                preserved += 1
                continue

            if not check_prediction(prediction):
                rejected += 1
                continue

            archive[key] = {
                "match_id": match["id"],
                "league": match["league"],
                "home": match["home"],
                "away": match["away"],
                "date": match["date"],
                "kickoff": match["kickoff"],
                "engine": engine,
                "model_version": prediction.get(
                    "model_version"
                ),
                "locked_at": now.isoformat(),
                "probabilities": prediction[
                    "probabilities"
                ],
                "score": list(
                    prediction["score"]
                ),
                "score_probability": prediction[
                    "score_probability"
                ],
                "expected_goals": prediction[
                    "expected_goals"
                ],
                "diagnostics": prediction.get(
                    "diagnostics", {}
                ),
                "distribution": [
                    [h, a, p]
                    for (h, a), p in
                    prediction["distribution"].items()
                ],
                "actual_score": None,
                "score_result": "BEKLIYOR",
                "goal_results": {
                    str(line): "BEKLIYOR"
                    for line in GOAL_LINES
                },
                "status": "BEKLIYOR",
            }

            added += 1

    return {
        "added": added,
        "preserved": preserved,
        "rejected": rejected,
    }


def settle_archive(archive, history):
    finished = {
        match["id"]: match
        for match in history
        if match["status"] == "FINISHED"
    }

    settled = 0

    for record in archive.values():
        if record["status"] != "BEKLIYOR":
            continue

        match = finished.get(
            record["match_id"]
        )

        if match is None:
            continue

        if (
            match["league"] != record["league"]
            or match["date"] != record["date"]
        ):
            continue

        h = match["home_goals"]
        a = match["away_goals"]

        if (
            type(h) is not int
            or type(a) is not int
            or h < 0
            or a < 0
        ):
            continue

        actual = [h, a]

        record["actual_score"] = actual

        record["score_result"] = (
            "DOGRU"
            if record["score"] == actual
            else "YANLIS"
        )

        record["goal_results"] = {
            str(line): (
                "DOGRU"
                if h + a > line
                else "YANLIS"
            )
            for line in GOAL_LINES
        }

        record["total_goal_error"] = abs(
            sum(record["score"]) - h - a
        )

        record["settled_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        record["status"] = "TAMAMLANDI"

        settled += 1

    return settled
