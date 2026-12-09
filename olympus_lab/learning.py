"""OLYMPUS LAB - Historical performance learning."""

import math

from datetime import datetime, timezone
from .config import GOAL_LINES


def prediction_loss(record):
    actual = record["actual_score"]
    total = sum(actual)

    errors = []

    for line in GOAL_LINES:
        probability = float(
            record["probabilities"][str(line)]
        )

        if not math.isfinite(probability):
            raise ValueError("Invalid probability")

        if not 0 <= probability <= 1:
            raise ValueError(
                "Probability outside unit interval"
            )

        outcome = float(total > line)

        errors.append(
            (probability - outcome) ** 2
        )

    return math.fsum(errors) / len(errors)


def update_scope(
    state, engine, scope, loss
):
    engine_state = state.setdefault(
        engine, {}
    )

    entry = engine_state.setdefault(
        scope,
        {"n": 0, "loss": 0.0},
    )

    entry["n"] += 1

    entry["loss"] += (
        loss - entry["loss"]
    ) / entry["n"]


def build_learning_state(
    archive, as_of=None
):
    as_of = as_of or datetime.now(
        timezone.utc
    )

    if as_of.tzinfo is None:
        raise ValueError("Timezone required")

    state = {}
    processed = 0
    errors = []

    for key, record in archive.items():
        if record.get("status") != "TAMAMLANDI":
            continue

        try:
            settled = datetime.fromisoformat(
                record["settled_at"]
            )

            if settled > as_of:
                continue

            kickoff = datetime.fromisoformat(
                record["kickoff"]
            )

            locked = datetime.fromisoformat(
                record["locked_at"]
            )

            if locked >= kickoff:
                raise ValueError(
                    "Late prediction"
                )

            loss = prediction_loss(record)

            engine = record["engine"]
            league = record["league"]

            profile = record.get(
                "diagnostics", {}
            ).get("fixture_profile")

            scopes = [
                "global",
                "league:" + league,
            ]

            if profile:
                scopes.extend([
                    "profile:" + profile,
                    "league:" + league
                    + ":" + profile,
                ])

            for scope in scopes:
                update_scope(
                    state,
                    engine,
                    scope,
                    loss,
                )

            total = sum(
                record["actual_score"]
            )

            for line in GOAL_LINES:
                p = float(
                    record["probabilities"][
                        str(line)
                    ]
                )

                y = float(total > line)

                line_loss = (p - y) ** 2

                update_scope(
                    state,
                    engine,
                    "line:" + str(line),
                    line_loss,
                )

                update_scope(
                    state,
                    engine,
                    "league:" + league
                    + ":line:" + str(line),
                    line_loss,
                )

            processed += 1

        except Exception as error:
            errors.append({
                "record": key,
                "error": str(error),
            })

    return {
        "state": state,
        "processed": processed,
        "errors": errors,
        "updated_at": as_of.isoformat(),
    }
