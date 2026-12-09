"""OLYMPUS LAB - Permanent sharded prediction archive."""

import hashlib
import json
import os
import tempfile

from datetime import datetime, timezone

from .config import ARCHIVE_DIR, GOAL_LINES
from .health import check_prediction

ARCHIVE_FILE = ARCHIVE_DIR / "predictions.json"
SHARD_DIR = ARCHIVE_DIR / "predictions_parts"


def read_archive_file(path):
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError(f"Invalid archive: {path}")

    return data


def shard_key(key):
    return hashlib.sha256(
        key.encode("utf-8")
    ).hexdigest()[:2]


def load_archive():
    archive = {}

    if ARCHIVE_FILE.exists():
        archive.update(
            read_archive_file(ARCHIVE_FILE)
        )

    if SHARD_DIR.exists():
        for path in sorted(
            SHARD_DIR.glob("*.json")
        ):
            records = read_archive_file(path)

            for key, record in records.items():
                if shard_key(key) != path.stem:
                    raise ValueError(
                        f"Invalid shard: {path}"
                    )

                archive[key] = record

    return archive


def atomic_write(path, data):
    fd, temporary = tempfile.mkstemp(
        dir=path.parent,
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
                separators=(",", ":"),
                allow_nan=False,
            )

            f.flush()
            os.fsync(f.fileno())

        if os.path.getsize(temporary) > 90000000:
            raise ValueError(
                f"Archive shard too large: {path}"
            )

        os.replace(temporary, path)

    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def save_archive(archive):
    SHARD_DIR.mkdir(
        parents=True, exist_ok=True
    )

    previous = load_archive()

    if not previous.keys() <= archive.keys():
        raise ValueError(
            "Archive protection: missing records"
        )

    shards = {}

    for key, record in archive.items():
        prefix = shard_key(key)

        shards.setdefault(
            prefix, {}
        )[key] = record

    for prefix, records in sorted(
        shards.items()
    ):
        path = SHARD_DIR / f"{prefix}.json"

        if path.exists():
            if read_archive_file(path) == records:
                continue

        atomic_write(path, records)

    verified = {}

    for path in sorted(
        SHARD_DIR.glob("*.json")
    ):
        verified.update(
            read_archive_file(path)
        )

    if verified != archive:
        raise ValueError(
            "Archive verification failed"
        )

    if ARCHIVE_FILE.exists():
        ARCHIVE_FILE.unlink()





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
