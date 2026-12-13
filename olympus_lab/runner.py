
"""OLYMPUS LAB - Integrated main runner."""

import argparse
import json
import os
import tempfile

from datetime import datetime, timezone

from .config import VERSION, REPORT_DIR
from .data_loader import load_data
from .health import health_report
from .engine_manager import run_all
from motor_ulke_filtresi import izin_var
from .archive import (
    load_archive,
    save_archive,
    lock_predictions,
    settle_archive,
)

from .learning import build_learning_state
from .performance import build_performance
from .performance_center import build_performance_center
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
from .consistency import build_consistency
from .independence import build_independence
from .deep_audit import build_deep_audit
from .decision_engine import build_decision_report

from .champions_archive import (
    load_champions,
    save_champions,
    archive_champions,
    build_champions_report,
)

from .backtest import run_backtest
from .decision_backtest import run_decision_backtest
from .optimizer import run_optimization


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

            f.flush()
            os.fsync(f.fileno())

        os.replace(
            temporary,
            REPORT_DIR / name,
        )

    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def run(
    backtest=False,
    optimize=False,
    dry_run=True,
):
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

    for result in results["matches"]:
        chaos = result["predictions"].get(
            "CHAOS X", {}
        )

        profile = chaos.get(
            "diagnostics", {}
        ).get("fixture_profile")

        if profile:
            for prediction in (
                result["predictions"].values()
            ):
                prediction.setdefault(
                    "diagnostics", {}
                )["fixture_profile"] = profile
    filtered_matches = [
        {
            **result,
            "predictions": {
                name: prediction
                for name, prediction in result["predictions"].items()
                if izin_var(name, result["match"]["league"])
            },
        }
        for result in results["matches"]
    ]

    locked = lock_predictions(
        archive,
        filtered_matches,
    )

    

    active_ids = {
        fixture["id"]
        for fixture in fixtures
    }

    active_archive = {
        key: record
        for key, record in archive.items()
        if record["match_id"] in active_ids
        and izin_var(record["engine"], record["league"])
    }

    top_lists = build_top_lists(
        active_archive,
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

    mythology = build_mythology_league(
        archive
    )

    champions = load_champions()

    archive_champions(
        champions,
        mythology,
    )

    consistency = build_consistency(
        archive
    )

    scores = build_score_center(
        archive
    )

    active_scores = build_score_center(
        active_archive
    )

    for engine, section in (
        scores["engines"].items()
    ):
        section["daily_scores"] = (
            active_scores["engines"][engine]
            ["daily_scores"]
        )

        section.pop("weekly_scores", None)
        section.pop("top5_scores", None)
        section.pop("top10_scores", None)

    arena = build_arena(archive)

    reports = {
        "performance.json":
            build_performance(archive),

        "performance_center.json":
            build_performance_center(
                archive,
                top_history,
            ),

        "mythology_league.json":
            mythology,

        "calibration.json":
            build_calibration(archive),

        "error_lab.json":
            build_error_lab(archive),

        "top_lists.json":
            top_lists,

        "top_archive.json":
            top_history,

        "score_center.json":
            scores,

        "arena.json":
            arena,

        "independence.json":
            build_independence(
                arena,
                top_lists,
            ),

        "deep_audit.json":
            build_deep_audit(results),

        "decision_engine.json":
            build_decision_report(results),

        "math_dna.json":
            build_math_dna(),

        "learning.json":
            learning,

        "consistency.json":
            consistency,

        "champions.json":
            build_champions_report(
                champions
            ),
    }

    deep_report = reports["deep_audit.json"]

    for engine in reports["math_dna.json"]["engines"]:
        usage = deep_report["engines"].get(
            engine["engine"], {}
        )

        engine["xg_connected"] = usage.get(
            "xg_connected", False
        )

        engine["xg_used_matches"] = usage.get(
            "xg_used", 0
        )

        engine["xg_usage_rate"] = usage.get(
            "usage_rate"
        )

        engine["xg_effective_weight"] = usage.get(
            "average_effective_weight"
        )

    health["deep_data"] = {
        "status": deep_report["status"],
        "coverage": deep_report["global"],
        "engines": deep_report["engines"],
    }

    if backtest:
        reports["backtest.json"] = run_backtest(
            history,
            parameters={},
        )

        reports["decision_backtest.json"] = (
            run_decision_backtest(history)
        )

    if optimize:
        reports["optimization.json"] = (
            run_optimization(
                history,
                active={},
                baseline=reports.get(
                    "backtest.json"
                ),
            )
        )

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

    health["match_errors"] = [
        {
            "match_id": r["match"]["id"],
            "errors": r["errors"],
        }
        for r in results["matches"]
        if r["errors"]
    ]

    health["consistency_errors"] = sum(
        r["invalid"]
        for r in consistency["engines"].values()
    )

    if (
        health["failed_matches"]
        or health["partial_matches"]
        or health["consistency_errors"]
        or learning["errors"]
    ):
        health["status"] = "WARNING"

    elif (
        fixtures
        and health["status"] == "DATA_OK"
    ):
        health["status"] = "PILOT_OK"

    health["production_ready"] = False
    health["dry_run"] = dry_run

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
        "health_status": health["status"],
        "production_ready": False,
        "dry_run": dry_run,
    }

    reports["summary.json"] = summary

    for report in reports.values():
        json.dumps(
            report,
            allow_nan=False,
        )

    if not dry_run:
        save_archive(archive)
        save_top_archive(top_history)
        save_champions(champions)

        for name, report in reports.items():
            save_report(name, report)

    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--backtest",
        action="store_true",
    )

    parser.add_argument(
        "--optimize",
        action="store_true",
    )

    parser.add_argument(
        "--write",
        action="store_true",
    )

    args = parser.parse_args()

    print(json.dumps(
        run(
            backtest=args.backtest,
            optimize=args.optimize,
            dry_run=not args.write,
        ),
        ensure_ascii=False,
        indent=2,
    ))
