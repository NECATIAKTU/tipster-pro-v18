
"""OLYMPUS LAB 2.0 - Independent read-only data bridge."""

import json

from collections import Counter
from datetime import datetime, timedelta, timezone

from .config import PROJECT_ROOT

from dunya_veri_merkezi.dogrulama import (
    normalize,
    tarih_dogrula,
    mac_anahtari,
    pasif_arsiv_ligi,
)


VERSION = "1.0.0"

FIXTURE_FILE = (
    PROJECT_ROOT / "gelecek_maclar.json"
)


def read_live_fixtures(
    path=FIXTURE_FILE,
    now=None,
):
    now = now or datetime.now(timezone.utc)

    report = {
        "version": VERSION,
        "source": path.name,
        "status": "NO_DATA",
        "accepted": 0,
        "rejected": 0,
        "leagues": {},
        "generated_at": None,
        "source_errors": 0,
        "read_only": True,
    }

    if not path.is_file():
        return [], report

    try:
        with path.open(
            "r", encoding="utf-8"
        ) as file:
            data = json.load(file)

        created = tarih_dogrula(
            data.get("olusturulma_utc")
        )

        if (
            created is None
            or created > now + timedelta(minutes=5)
            or now - created > timedelta(hours=24)
        ):
            report["status"] = "STALE_SOURCE"
            return [], report

        report["generated_at"] = created.isoformat()

        records = data.get("maclar")

        if not isinstance(records, list):
            raise ValueError("Invalid fixture format")

        errors = data.get("hatalar", [])

        report["source_errors"] = (
            len(errors)
            if isinstance(errors, list)
            else 0
        )

        accepted = {}
        conflicts = set()

        for raw in records:
            if not isinstance(raw, dict):
                report["rejected"] += 1
                continue

            league = str(
                raw.get("lig_kodu") or ""
            ).strip().lower()

            home = str(
                raw.get("ev_sahibi") or ""
            ).strip()

            away = str(
                raw.get("deplasman") or ""
            ).strip()

            kickoff = tarih_dogrula(
                raw.get("tarih")
            )

            if (
                not league
                or pasif_arsiv_ligi(league)
                or league.startswith("uefa.")
                or not normalize(home)
                or not normalize(away)
                or normalize(home) == normalize(away)
                or kickoff is None
                or kickoff <= now
                or not raw.get("kaynak")
                or raw.get("durum") != "SCHEDULED"
                or raw.get("ev_gol") is not None
                or raw.get("dep_gol") is not None
            ):
                report["rejected"] += 1
                continue

            match_id = mac_anahtari(raw)

            record = {
                "id": match_id,
                "league": league,
                "home": home,
                "away": away,
                "home_key": normalize(home),
                "away_key": normalize(away),
                "date": kickoff.date().isoformat(),
                "kickoff": kickoff.isoformat(),
                "date_only": False,
                "home_goals": None,
                "away_goals": None,
                "source": raw["kaynak"],
                "season": raw.get("sezon"),
                "status": "SCHEDULED",
            }

            if match_id in conflicts:
                report["rejected"] += 1
                continue

            if match_id in accepted:
                old = accepted[match_id]

                if old["kickoff"] != record["kickoff"]:
                    conflicts.add(match_id)
                    del accepted[match_id]

                report["rejected"] += 1
                continue

            accepted[match_id] = record

        rows = sorted(
            accepted.values(),
            key=lambda row: row["kickoff"],
        )

        report["accepted"] = len(rows)
        report["conflicts"] = len(conflicts)

        report["leagues"] = dict(
            Counter(row["league"] for row in rows)
        )

        report["status"] = (
            "AVAILABLE"
            if rows
            else "NO_VALID_FIXTURES"
        )

        return rows, report

    except Exception as error:
        report["status"] = "ERROR"
        report["error"] = str(error)
        return [], report


def merge_fixtures(
    existing,
    incoming,
    history,
    blocked=None,
):
    blocked = set(blocked or ())
    rejected = Counter()

    history_ids = {
        row["id"] for row in history
    }

    history_leagues = {
        row["league"] for row in history
    }

    result = {
        row["id"]: row
        for row in existing
        if row["id"] not in blocked
        and row["id"] not in history_ids
    }

    added = 0

    for row in incoming:
        match_id = row["id"]

        if match_id in blocked:
            rejected["QUARANTINE"] += 1
            continue

        if match_id in history_ids:
            rejected["ALREADY_FINISHED"] += 1
            continue

        if row["league"] not in history_leagues:
            rejected["NO_LEAGUE_HISTORY"] += 1
            continue

        if match_id in result:
            if (
                result[match_id]["kickoff"]
                != row["kickoff"]
            ):
                rejected["KICKOFF_CONFLICT"] += 1

            else:
                rejected["DUPLICATE"] += 1

            continue

        result[match_id] = row
        added += 1

    rows = sorted(
        result.values(),
        key=lambda row: row["kickoff"],
    )

    report = {
        "existing": len(existing),
        "incoming": len(incoming),
        "added": added,
        "total": len(rows),
        "rejected": dict(rejected),
        "league_count": len({
            row["league"] for row in rows
        }),
        "leagues": dict(
            Counter(row["league"] for row in rows)
        ),
    }

    return rows, report
