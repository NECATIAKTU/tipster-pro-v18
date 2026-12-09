
"""OLYMPUS LAB 2.0 - Read-only historical data bridge."""

import json
import os

from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from dunya_veri_merkezi.dogrulama import (
    normalize,
    tarih_dogrula,
    mac_anahtari,
    skor_dogrula,
    pasif_arsiv_ligi,
)

from dvm_entegrasyon import (
    _club_identity,
    DVM_LIGLER,
)


VERSION = "1.0.0"

SOURCES = {
    "OpenLigaDB",
    "OpenFootball",
    "OpenFootball-Europe",
}


def identity(league, name):
    return _club_identity(league, name)


def build_team_index(history, fixtures):
    names = defaultdict(set)
    fixture_names = defaultdict(set)

    for row in history:
        league = row["league"]

        for field in ("home", "away"):
            name = row[field]

            names[
                (league, identity(league, name))
            ].add(name)

    for row in fixtures:
        league = row["league"]

        for field in ("home", "away"):
            name = row[field]

            fixture_names[
                (league, identity(league, name))
            ].add(name)

    for key, values in fixture_names.items():
        if key not in names:
            names[key].update(values)

    return names


def resolve_team(index, league, name):
    candidates = index.get(
        (league, identity(league, name)),
        set(),
    )

    if len(candidates) != 1:
        return None

    return next(iter(candidates))


def signature(row):
    league = row["league"]

    return (
        league,
        row["date"],
        identity(league, row["home"]),
        identity(league, row["away"]),
    )


def merge_history(
    history,
    fixtures,
    blocked=None,
    path=None,
    now=None,
):
    now = now or datetime.now(timezone.utc)
    blocked = set(blocked or ())

    report = {
        "version": VERSION,
        "status": "NO_DATA",
        "existing": len(history),
        "incoming": 0,
        "added": 0,
        "total": len(history),
        "rejected": {},
        "leagues": {},
        "source_statuses": {},
        "read_only": True,
    }

    if path is None:
        temp = os.environ.get("RUNNER_TEMP")

        if not temp:
            return history, report

        path = Path(temp) / "olympus_history.json"

    path = Path(path)

    if not path.is_file():
        return history, report

    rejected = Counter()

    try:
        payload = json.loads(
            path.read_text(encoding="utf-8")
        )

        created = tarih_dogrula(
            payload.get("created")
        )

        if (
            created is None
            or created > now + timedelta(minutes=5)
            or now - created > timedelta(hours=24)
        ):
            report["status"] = "STALE_SOURCE"
            return history, report

        groups = payload.get("history")

        if not isinstance(groups, dict):
            raise ValueError("Invalid history format")

        report["source_statuses"] = (
            payload.get("statuses", {})
        )

        index = build_team_index(
            history, fixtures
        )

        existing = defaultdict(list)

        for row in history:
            existing[signature(row)].append(row)

        candidates = defaultdict(list)

        for league, rows in groups.items():
            if (
                league not in DVM_LIGLER
                or pasif_arsiv_ligi(league)
                or not isinstance(rows, list)
            ):
                continue

            for raw in rows:
                report["incoming"] += 1

                if not isinstance(raw, dict):
                    rejected["INVALID_RECORD"] += 1
                    continue

                if (
                    raw.get("lig_kodu") != league
                    or raw.get("durum") != "FINISHED"
                    or raw.get("kaynak") not in SOURCES
                ):
                    rejected["INVALID_SOURCE"] += 1
                    continue

                day = tarih_dogrula(
                    raw.get("tarih"),
                    sadece_tarih=True,
                )

                if isinstance(day, datetime):
                    day = day.date()

                hg = raw.get("ev_gol")
                ag = raw.get("dep_gol")

                if (
                    day is None
                    or day >= now.date()
                    or not skor_dogrula(hg)
                    or not skor_dogrula(ag)
                ):
                    rejected["INVALID_RESULT"] += 1
                    continue

                if mac_anahtari(raw) in blocked:
                    rejected["QUARANTINE"] += 1
                    continue

                home = resolve_team(
                    index,
                    league,
                    raw.get("ev_sahibi"),
                )

                away = resolve_team(
                    index,
                    league,
                    raw.get("deplasman"),
                )

                if (
                    not home
                    or not away
                    or normalize(home) == normalize(away)
                ):
                    rejected["AMBIGUOUS_TEAM"] += 1
                    continue

                canonical = {
                    "lig_kodu": league,
                    "tarih": day.isoformat(),
                    "ev_sahibi": home,
                    "deplasman": away,
                }

                match_id = mac_anahtari(canonical)

                if match_id in blocked:
                    rejected["QUARANTINE"] += 1
                    continue

                record = {
                    "id": match_id,
                    "league": league,
                    "home": home,
                    "away": away,
                    "home_key": normalize(home),
                    "away_key": normalize(away),
                    "date": day.isoformat(),
                    "kickoff": day.isoformat(),
                    "date_only": True,
                    "home_goals": hg,
                    "away_goals": ag,
                    "source": raw["kaynak"],
                    "season": raw.get("sezon"),
                    "status": "FINISHED",
                }

                candidates[signature(record)].append(
                    (
                        record,
                        bool(
                            raw.get("yalnizca_dogrulama")
                        ),
                    )
                )

        result = list(history)
        known_ids = {
            row["id"] for row in history
        }

        added_by_league = Counter()

        for key, records in candidates.items():
            scores = {
                (
                    row["home_goals"],
                    row["away_goals"],
                )
                for row, _ in records
            }

            if len(scores) != 1:
                rejected["SCORE_CONFLICT"] += 1
                continue

            old_rows = existing.get(key, [])

            if old_rows:
                old_scores = {
                    (
                        row["home_goals"],
                        row["away_goals"],
                    )
                    for row in old_rows
                }

                if old_scores != scores:
                    rejected["SCORE_CONFLICT"] += 1
                else:
                    rejected["DUPLICATE"] += 1

                continue

            eligible = [
                row for row, verify_only in records
                if not verify_only
            ]

            if not eligible:
                rejected["VERIFICATION_ONLY"] += 1
                continue

            record = eligible[0]

            if record["id"] in known_ids:
                rejected["DUPLICATE"] += 1
                continue

            league, day, home, away = key

            nearby = False
            match_day = datetime.fromisoformat(day)

            for offset in (-1, 1):
                nearby_day = (
                    match_day + timedelta(days=offset)
                ).date().isoformat()

                if (
                    league,
                    nearby_day,
                    home,
                    away,
                ) in existing:
                    nearby = True
                    break

            if nearby:
                rejected["DATE_CONFLICT"] += 1
                continue

            result.append(record)
            known_ids.add(record["id"])
            existing[key].append(record)

            added_by_league[league] += 1

        result.sort(
            key=lambda row: (
                row["date"], row["id"]
            )
        )

        report["added"] = (
            len(result) - len(history)
        )

        report["total"] = len(result)
        report["rejected"] = dict(rejected)
        report["leagues"] = dict(added_by_league)

        report["status"] = (
            "UPDATED"
            if report["added"]
            else "NO_NEW_RESULTS"
        )

        return result, report

    except Exception as error:
        report["status"] = "ERROR"
        report["error"] = str(error)

        return history, report
