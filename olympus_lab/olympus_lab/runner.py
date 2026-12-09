"""OLYMPUS LAB - Independent main runner."""

import json
import os
import tempfile

from datetime import datetime, timezone

from .config import VERSION, REPORT_DIR
from .data_loader import load_data
from .health import health_report
from .engine_manager import run_all

from .archive import (
    load_archive,
    save_archive,
    lock_predictions,
    settle_archive,
)

from .learning import build_learning_state
from .performance import build_performance
from .mythology_league import build_mythology_league
from .calibration import build_calibration
from .error_lab import build_error_lab
from .top_lists import build_top_lists

from .top_archive import (
    load_top_archive,
    save_top_archive,
    archive_top_lists,
    settle_top_lists,
)

from .score_center import build_score_center
from .arena import build_arena
from .math_dna import build_math_dna


def save_report(name, data):
    REPORT_DIR.mkdir(
        parents=True, exist_ok=True
    )

    fd, temporary = tempfile.mkstemp(
        dir=REPORT_DIR,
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

        os.replace(
            temporary,
            REPORT_DIR / name,
        )

    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def run():
    now = datetime.now(timezone.utc)

    data = load_data(now=now)

    health = health_report(data)

    if health["status"] == "CRITICAL":
        raise RuntimeError(
            "OLYMPUS data health failure"
        )

    history = data["history"]
    fixtures = data["fixtures"]

    archive = load_archive()

    settled = settle_archive(
        archive, history
    )

    learning = build_learning_state(
        archive
    )

    results = run_all(
        history,
        fixtures,
        learning_state=learning["state"],
    )

    locked = lock_predictions(
        archive,
        results["matches"],
    )

    top_lists = build_top_lists(
        archive,
        now=datetime.now(timezone.utc),
    )

    top_history = load_top_archive()

    new_lists = archive_top_lists(
        top_history,
        top_lists,
    )

    settle_top_lists(
        top_history,
        archive,
    )

    reports = {
        "performance.json":
            build_performance(archive),

        "mythology_league.json":
            build_mythology_league(archive),

        "calibration.json":
            build_calibration(archive),

        "error_lab.json":
            build_error_lab(archive),

        "top_lists.json":
            top_lists,

        "top_archive.json":
            top_history,

        "score_center.json":
            build_score_center(archive),

        "arena.json":
            build_arena(archive),

        "math_dna.json":
            build_math_dna(),

        "learning.json":
            learning,
    }

    health["engines"] = results[
        "engine_summary"
    ]

    health["total_matches"] = results[
        "total_matches"
    ]

    health["complete_matches"] = results[
        "complete_matches"
    ]

    health["partial_matches"] = results[
        "partial_matches"
    ]

    health["failed_matches"] = results[
        "failed_matches"
    ]

    health["production_ready"] = False

    reports["health.json"] = health

    summary = {
        "system": "OLYMPUS LAB",
        "version": VERSION,
        "generated_at": now.isoformat(),
        "history_count": len(history),
        "fixture_count": len(fixtures),
        "settled_predictions": settled,
        "archive_status": locked,
        "new_top_lists": new_lists,
        "engine_summary": results[
            "engine_summary"
        ],
        "production_ready": False,
    }

    reports["summary.json"] = summary

    save_archive(archive)
    save_top_archive(top_history)

    for name, report in reports.items():
        save_report(name, report)

    return summary


if __name__ == "__main__":
    print(json.dumps(
        run(),
        ensure_ascii=False,
        indent=2,
    ))
