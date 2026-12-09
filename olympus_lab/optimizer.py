
"""OLYMPUS LAB - Controlled parameter experiments."""

from .config import ENGINES
from .backtest import run_backtest
from .champion_challenger import compare_models


CANDIDATES = {
    "ZEUS X": {
        "prior_strength": 8.0,
        "venue_weight": 0.65,
        "attack_weight": 0.55,
    },
    "ATHENA X": {
        "prior_strength": 12.0,
        "venue_weight": 0.55,
        "form_weight": 0.35,
    },
    "APOLLO X": {
        "prior_strength": 10.0,
        "variance_weight": 0.65,
    },
    "ODIN X": {
        "prior_strength": 12.0,
        "venue_weight": 0.55,
    },
    "HADES X": {
        "prior_strength": 10.0,
        "sensitivity": 0.35,
    },
}


def run_optimization(
    history,
    active=None,
    baseline=None,
):
    active = active or {}

    dates = sorted({
        match["date"]
        for match in history
    })

    if len(dates) < 20:
        return {
            "status": "INSUFFICIENT_HISTORY",
            "parameters": active,
            "experiments": {},
            "automatic_promotion": False,
        }

    cutoff = dates[int(len(dates) * 0.8)]

    baseline_reused = baseline is not None

    if baseline is None:
        baseline = run_backtest(
            history,
            parameters=active,
        )

    trial_parameters = {
        name: dict(values)
        for name, values in active.items()
    }

    for engine, values in CANDIDATES.items():
        trial_parameters.setdefault(
            engine, {}
        ).update(values)

    challenger = run_backtest(
        history,
        parameters=trial_parameters,
    )

    experiments = {}

    proposed = {
        name: dict(values)
        for name, values in active.items()
    }

    for engine in ENGINES:
        old = [
            row
            for row in baseline["results"][engine]
            if row["date"] >= cutoff
        ]

        new = [
            row
            for row in challenger["results"][engine]
            if row["date"] >= cutoff
        ]

        old_ids = {
            row["match_id"]
            for row in old
        }

        new_ids = {
            row["match_id"]
            for row in new
        }

        comparable = (
            bool(old)
            and len(old) == len(new)
            and len(old_ids) == len(old)
            and len(new_ids) == len(new)
            and old_ids == new_ids
        )

        if comparable:
            old.sort(
                key=lambda row: row["match_id"]
            )

            new.sort(
                key=lambda row: row["match_id"]
            )

            decision = compare_models(old, new)

        else:
            decision = {
                "promote": False,
                "status": "NOT_COMPARABLE",
            }

        if (
            engine in CANDIDATES
            and comparable
            and decision.get("promote")
        ):
            proposed[engine] = dict(
                trial_parameters[engine]
            )

        experiments[engine] = {
            "current_parameters": active.get(
                engine, {}
            ),
            "candidate_parameters": (
                trial_parameters.get(engine, {})
            ),
            "comparable": comparable,
            "baseline_matches": len(old),
            "challenger_matches": len(new),
            "comparison": decision,
        }

    return {
        "status": "REVIEW_REQUIRED",
        "validation_start": cutoff,
        "parameters": active,
        "proposed_parameters": proposed,
        "experiments": experiments,
        "baseline_summary": baseline["summary"],
        "challenger_summary": challenger["summary"],
        "baseline_reused": baseline_reused,
        "automatic_promotion": False,
    }
