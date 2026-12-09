"""OLYMPUS LAB - Independent TOP lists."""

from datetime import datetime, timedelta, timezone

from .config import ENGINES, TOP_LINES, TOP_LISTS, TIMEZONE


def build_top_lists(archive, now=None):
    now = now or datetime.now(timezone.utc)

    if now.tzinfo is None:
        raise ValueError("Timezone required")

    today = now.astimezone(TIMEZONE).date()
    output = {}

    for engine in ENGINES:
        candidates = []

        for record in archive.values():
            if record["engine"] != engine:
                continue

            if record["status"] != "BEKLIYOR":
                continue

            kickoff = datetime.fromisoformat(
                record["kickoff"]
            )

            if kickoff.tzinfo is None:
                continue

            if kickoff <= now:
                continue

            local_date = kickoff.astimezone(
                TIMEZONE
            ).date()

            for line in TOP_LINES:
                probability = float(
                    record["probabilities"][str(line)]
                )

                candidates.append({
                    "match_id": record["match_id"],
                    "engine": engine,
                    "league": record["league"],
                    "home": record["home"],
                    "away": record["away"],
                    "date": local_date.isoformat(),
                    "kickoff": record["kickoff"],
                    "line": line,
                    "probability": probability,
                    "score": record["score"],
                    "score_probability": record[
                        "score_probability"
                    ],
                })

        output[engine] = {}

        for name, (limit, days) in TOP_LISTS.items():
            end = today + timedelta(days=days)

            eligible = [
                r for r in candidates
                if today.isoformat() <= r["date"]
                < end.isoformat()
            ]

            if name != "TOP20_MIX":
                eligible.sort(
                    key=lambda r: (
                        -r["probability"],
                        -r["line"],
                        r["kickoff"],
                    )
                )
            else:
                eligible.sort(
                    key=lambda r: (
                        -(r["probability"]
                          * (r["line"] / 2.5) ** 0.35),
                        r["kickoff"],
                    )
                )

            selected = []
            used = set()

            for row in eligible:
                if row["match_id"] in used:
                    continue

                selected.append(row)
                used.add(row["match_id"])

                if len(selected) == limit:
                    break

            output[engine][name] = {
                "requested": limit,
                "available": len(selected),
                "predictions": selected,
            }

    return output
