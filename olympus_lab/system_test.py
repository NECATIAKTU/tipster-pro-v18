"""OLYMPUS LAB - Independent system integration test."""

import hashlib
import json
import sys
import traceback

from datetime import datetime, timezone
from pathlib import Path

from .config import ENGINES, DATA_BANK, REPORT_DIR
from .data_loader import load_data
from .engine_manager import run_all
from .health import check_prediction
from .deep_data import load_deep_data
from .runner import run


def fingerprint(path):
    path = Path(path)

    if not path.exists():
        return None

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def snapshot(root):
    root = Path(root)

    if not root.exists():
        return {}

    return {
        str(path): fingerprint(path)
        for path in root.rglob("*.json")
        if path.is_file()
    }


def system_test():
    now = datetime.now(timezone.utc)

    checks = []
    details = {}

    def check(name, condition, detail=None):
        checks.append({
            "test": name,
            "status": "PASS" if condition else "FAIL",
            "detail": detail,
        })

    bank_before = fingerprint(DATA_BANK)

    lab_root = Path(__file__).resolve().parent

    archive_before = snapshot(lab_root)
    reports_before = snapshot(REPORT_DIR)

    try:
        data = load_data(now=now)

        history = data["history"]
        fixtures = data["fixtures"]

        check(
            "HISTORY_DATA",
            bool(history),
            len(history),
        )

        check(
            "FIXTURE_DATA",
            bool(fixtures),
            len(fixtures),
        )

        check(
            "SIX_ENGINES",
            len(ENGINES) == 6,
            list(ENGINES),
        )

        results = run_all(history, fixtures)

        check(
            "ALL_FIXTURES_PROCESSED",
            results["total_matches"] == len(fixtures)
            and len(results["matches"]) == len(fixtures),
            results["total_matches"],
        )

        details["engine_summary"] = results[
            "engine_summary"
        ]

        invalid = []
        errors = []
        xg_used = 0
        xg_available = 0

        for match in results["matches"]:
            match_id = match["match"]["id"]

            if match["errors"]:
                errors.append({
                    "match_id": match_id,
                    "errors": match["errors"],
                })

            external = match.get(
                "features", {}
            ).get("external_data", {})

            if external.get("xg_available"):
                xg_available += 1

            for engine, prediction in (
                match["predictions"].items()
            ):
                if not check_prediction(prediction):
                    invalid.append({
                        "match_id": match_id,
                        "engine": engine,
                    })

                if (
                    engine == "ATHENA X"
                    and prediction.get(
                        "diagnostics", {}
                    ).get("xg_connected")
                ):
                    xg_used += 1

        check(
            "MATHEMATICAL_CONSISTENCY",
            not invalid,
            invalid,
        )

        check(
            "ENGINE_EXECUTION",
            bool(fixtures)
            and not errors
            and results["complete_matches"] == len(fixtures),
            errors,
        )

        index, xg_report = load_deep_data()

        details["deep_data"] = xg_report

        details["xg_available_matches"] = xg_available
        details["athena_xg_used"] = xg_used

        checks.append({
            "test": "REAL_XG_USAGE",
            "status": (
                "PASS" if xg_used > 0
                else "WARNING"
            ),
            "detail": {
                "available": xg_available,
                "used": xg_used,
            },
        })

        summary = run(dry_run=True)

        check(
            "INTEGRATED_RUNNER",
            summary.get("dry_run") is True,
            summary,
        )

    except Exception as error:
        check(
            "SYSTEM_EXECUTION",
            False,
            str(error),
        )

        details["traceback"] = traceback.format_exc()

    check(
        "SOURCE_DATA_PROTECTED",
        bank_before == fingerprint(DATA_BANK),
    )

    check(
        "ARCHIVES_PROTECTED",
        archive_before == snapshot(lab_root),
    )

    check(
        "REPORTS_PROTECTED",
        reports_before == snapshot(REPORT_DIR),
    )

    root = lab_root.parent

    panel = root / "olympus.html"
    main_panel = root / "index.html"

    check(
        "OLYMPUS_PANEL_EXISTS",
        panel.is_file(),
    )

    check(
        "MAIN_PANEL_CONNECTION",
        main_panel.is_file()
        and "olympus.html" in main_panel.read_text(
            encoding="utf-8"
        ),
    )

    failures = sum(
        row["status"] == "FAIL"
        for row in checks
    )

    warnings = sum(
        row["status"] == "WARNING"
        for row in checks
    )

    return {
        "system": "OLYMPUS LAB",
        "center": "SYSTEM INTEGRATION TEST",
        "timestamp": now.isoformat(),
        "status": (
            "FAIL" if failures
            else "WARNING" if warnings
            else "PASS"
        ),
        "total_checks": len(checks),
        "failures": failures,
        "warnings": warnings,
        "checks": checks,
        "details": details,
    }


if __name__ == "__main__":
    result = system_test()

    print(json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    ))

    sys.exit(
        1 if result["failures"] else 0
    )
