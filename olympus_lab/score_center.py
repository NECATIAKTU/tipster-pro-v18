"""OLYMPUS LAB - Independent score center."""

from datetime import datetime, timedelta, timezone
from .config import ENGINES, TIMEZONE


def score_metrics(records):
    finished = [
        r for r in records
        if r["status"] == "TAMAMLANDI"
        and r.get("actual_score") is not None
    ]

    n = len(finished)

    correct = sum(
        r["score"] == r["actual_score"]
        for r in finished
    )

    home_error = sum(
        abs(r["score"][0] - r["actual_score"][0])
        for r in finished
    )

    away_error = sum(
        abs(r["score"][1] - r["actual_score"][1])
        for r in finished
    )

    total_error = sum(
        abs(sum(r["score"]) - sum(r["actual_score"]))
        for r in finished
    )

    total_correct = sum(
        sum(r["score"]) == sum(r["actual_score"])
        for r in finished
    )

    return {
        "predictions": len(records),
        "completed": n,
        "pending": len(records) - n,
        "correct": correct,
        "wrong": n - correct,
        "accuracy": round(100 * correct / n, 2) if n else None,
        "total_goals_correct": total_correct,
        "total_goals_accuracy": (
            round(100 * total_correct / n, 2)
            if n else None
        ),
        "home_goal_mae": round(home_error / n, 4) if n else None,
        "away_goal_mae": round(away_error / n, 4) if n else None,
        "total_goal_mae": round(total_error / n, 4) if n else None,
    }


def score_card(record):
    actual = record.get("actual_score")

    return {
        "match_id": record["match_id"],
        "engine": record["engine"],
        "league": record["league"],
        "home": record["home"],
        "away": record["away"],
        "date": record["date"],
        "kickoff": record["kickoff"],
        "predicted_score": record["score"],
        "score_probability": record["score_probability"],
        "expected_goals": record.get("expected_goals"),
        "actual_score": actual,
        "result": record.get("score_result", "BEKLIYOR"),
        "total_goal_error": (
            abs(sum(record["score"]) - sum(actual))
            if actual is not None else None
        ),
        "locked_at": record.get("locked_at"),
        "model_version": record.get("model_version"),
    }


def build_score_center(
    archive,
    now=None,
    start_date=None,
    end_date=None,
):
    now = now or datetime.now(timezone.utc)

    if now.tzinfo is None:
        raise ValueError("Timezone required")

    today = now.astimezone(TIMEZONE).date()
    week_end = today + timedelta(days=7)

    output = {}

    for engine in ENGINES:
        records = [
            r for r in archive.values()
            if r["engine"] == engine
        ]

        future = []

        for record in records:
            kickoff = datetime.fromisoformat(
                record["kickoff"]
            )

            if kickoff.tzinfo is None:
                continue

            if kickoff <= now:
                continue

            if record["status"] != "BEKLIYOR":
                continue

            local_date = kickoff.astimezone(
                TIMEZONE
            ).date()

            future.append((local_date, record))

        daily = [
            r for d, r in future
            if d == today
        ]

        weekly = [
            r for d, r in future
            if today <= d < week_end
        ]

        daily.sort(key=lambda r: r["kickoff"])
        weekly.sort(key=lambda r: r["kickoff"])

        ranked = sorted(
            daily,
            key=lambda r: (
                -float(r["score_probability"]),
                r["kickoff"],
            ),
        )

        filtered = [
            r for r in records
            if (
                not start_date
                or r["date"] >= start_date
            )
            and (
                not end_date
                or r["date"] <= end_date
            )
        ]

        completed = [
            r for r in filtered
            if r["status"] == "TAMAMLANDI"
        ]

        completed.sort(
            key=lambda r: r["kickoff"],
            reverse=True,
        )

        output[engine] = {
            "daily_scores": [
                score_card(r) for r in daily
            ],
            "weekly_scores": [
                score_card(r) for r in weekly
            ],
            "top5_scores": [
                score_card(r) for r in ranked[:5]
            ],
            "top10_scores": [
                score_card(r) for r in ranked[:10]
            ],
            "score_results": [
                score_card(r) for r in completed
            ],
            "performance": score_metrics(filtered),
            "all_time_performance": score_metrics(records),
            "league_performance": {
                league: score_metrics([
                    r for r in filtered
                    if r["league"] == league
                ])
                for league in sorted({
                    r["league"] for r in filtered
                })
            },
        }

    return {
        "generated_at": now.isoformat(),
        "start_date": start_date,
        "end_date": end_date,
        "engines": output,
    }
