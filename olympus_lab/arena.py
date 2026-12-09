"""OLYMPUS LAB - Six-engine comparison arena."""

from datetime import datetime, timezone
from collections import defaultdict

from .config import ENGINES, GOAL_LINES


def build_arena(archive, now=None):
    now = now or datetime.now(timezone.utc)

    if now.tzinfo is None:
        raise ValueError("Timezone required")

    grouped = defaultdict(dict)

    for record in archive.values():
        engine = record["engine"]

        if engine not in ENGINES:
            continue

        grouped[record["match_id"]][engine] = record

    matches = []

    for match_id, records in grouped.items():
        first = next(iter(records.values()))

        comparisons = {}
        goal_comparison = {}
        score_votes = defaultdict(list)

        for engine in ENGINES:
            record = records.get(engine)

            if record is None:
                comparisons[engine] = {
                    "status": "VERI_YOK"
                }
                continue

            score = record["score"]

            score_key = (
                str(score[0]) + "-" + str(score[1])
            )

            score_votes[score_key].append(engine)

            comparisons[engine] = {
                "status": record["status"],
                "probabilities": record["probabilities"],
                "score": score,
                "score_probability": record["score_probability"],
                "expected_goals": record.get("expected_goals"),
                "actual_score": record.get("actual_score"),
                "score_result": record.get("score_result"),
                "goal_results": record.get("goal_results", {}),
                "model_version": record.get("model_version"),
                "locked_at": record.get("locked_at"),
            }

        for line in GOAL_LINES:
            key = str(line)

            values = {
                engine: float(
                    record["probabilities"][key]
                )
                for engine, record in records.items()
            }

            ordered = sorted(
                values.items(),
                key=lambda item: (-item[1], item[0]),
            )

            highest = ordered[0][1]
            lowest = ordered[-1][1]

            goal_comparison[key] = {
                "probabilities": values,
                "highest_engines": [
                    name for name, p in ordered
                    if abs(p - highest) < 1e-12
                ],
                "lowest_engines": [
                    name for name, p in ordered
                    if abs(p - lowest) < 1e-12
                ],
                "highest_probability": highest,
                "lowest_probability": lowest,
                "disagreement": round(
                    highest - lowest, 6
                ),
                "engine_count": len(values),
            }

        actual_scores = {
            tuple(r["actual_score"])
            for r in records.values()
            if r.get("actual_score") is not None
        }

        actual_score = (
            list(next(iter(actual_scores)))
            if len(actual_scores) == 1
            else None
        )

        kickoff = datetime.fromisoformat(
            first["kickoff"]
        )

        if kickoff.tzinfo is None:
            continue

        matches.append({
            "match_id": match_id,
            "league": first["league"],
            "home": first["home"],
            "away": first["away"],
            "date": first["date"],
            "kickoff": first["kickoff"],
            "engine_count": len(records),
            "complete": len(records) == len(ENGINES),
            "engines": comparisons,
            "goal_comparison": goal_comparison,
            "score_agreement": dict(score_votes),
            "actual_score": actual_score,
            "result_conflict": len(actual_scores) > 1,
            "upcoming": kickoff > now,
        })

    matches.sort(
        key=lambda r: datetime.fromisoformat(
            r["kickoff"]
        )
    )

    upcoming = [
        r for r in matches
        if r["upcoming"]
    ]

    history = [
        r for r in matches
        if not r["upcoming"]
    ]

    history.reverse()

    return {
        "generated_at": now.isoformat(),
        "total_matches": len(matches),
        "complete_matches": sum(
            r["complete"] for r in matches
        ),
        "upcoming_matches": upcoming,
        "historical_matches": history,
    }
