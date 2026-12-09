"""OLYMPUS LAB - Champion and Challenger."""

import math


MIN_TEST_MATCHES = 100
MIN_IMPROVEMENT = 0.02


def compare_models(champion, challenger):
    current = {}
    candidate = {}

    for row in champion:
        current[row["match_id"]] = row

    for row in challenger:
        candidate[row["match_id"]] = row

    common = sorted(
        set(current) & set(candidate)
    )

    report = {
        "matches": len(common),
        "status": "WAITING",
        "promote": False,
    }

    if len(common) < MIN_TEST_MATCHES:
        report["reason"] = "INSUFFICIENT_DATA"
        return report

    old_losses = []
    new_losses = []

    for match_id in common:
        old = current[match_id]
        new = candidate[match_id]

        if old.get("actual_score") != new.get(
            "actual_score"
        ):
            report["reason"] = "RESULT_MISMATCH"
            return report

        if not old.get("out_of_sample"):
            report["reason"] = "INVALID_TEST"
            return report

        if not new.get("out_of_sample"):
            report["reason"] = "INVALID_TEST"
            return report

        a = float(old["loss"])
        b = float(new["loss"])

        if not (
            math.isfinite(a)
            and math.isfinite(b)
            and a >= 0
            and b >= 0
        ):
            report["reason"] = "INVALID_LOSS"
            return report

        old_losses.append(a)
        new_losses.append(b)

    n = len(common)

    old_mean = sum(old_losses) / n
    new_mean = sum(new_losses) / n

    improvement = (
        (old_mean - new_mean)
        / max(old_mean, 1e-12)
    )

    differences = [
        a - b
        for a, b in zip(
            old_losses, new_losses
        )
    ]

    mean = sum(differences) / n

    variance = sum(
        (d - mean) ** 2
        for d in differences
    ) / (n - 1)

    standard_error = math.sqrt(
        variance / n
    )

    lower_bound = (
        mean - 1.96 * standard_error
    )

    approved = (
        improvement >= MIN_IMPROVEMENT
        and lower_bound > 0
    )

    report.update({
        "status": (
            "CANDIDATE_APPROVED"
            if approved
            else "CHAMPION_RETAINED"
        ),
        "champion_loss": round(old_mean, 6),
        "challenger_loss": round(new_mean, 6),
        "improvement_pct": round(
            improvement * 100, 4
        ),
        "lower_bound": round(
            lower_bound, 6
        ),
        "promote": approved,
    })

    return report
