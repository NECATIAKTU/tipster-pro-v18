"""OLYMPUS LAB - Independent engine manager."""

from . import (
    zeus_x,
    athena_x,
    apollo_x,
    odin_x,
    hades_x,
    chaos_x,
)

from .features import build_features
from .health import check_prediction
from .config import ENGINES


BASE_MODELS = {
    "ZEUS X": zeus_x,
    "ATHENA X": athena_x,
    "APOLLO X": apollo_x,
    "ODIN X": odin_x,
    "HADES X": hades_x,
}


def run_match(
    history,
    fixture,
    learning_state=None,
    parameters=None,
):
    learning_state = learning_state or {}
    parameters = parameters or {}

    predictions = {}
    errors = {}
    engine_health = {}

    features = build_features(
        history, fixture
    )

    for name, model in BASE_MODELS.items():
        try:
            prediction = model.calculate(
                features,
                parameters.get(name),
            )

            if prediction["engine"] != name:
                raise ValueError(
                    "Engine identity mismatch"
                )

            if not check_prediction(prediction):
                raise ValueError(
                    "Invalid mathematical prediction"
                )

            predictions[name] = prediction
            engine_health[name] = "OK"

        except Exception as error:
            errors[name] = str(error)
            engine_health[name] = "ERROR"

    try:
        prediction = chaos_x.calculate(
            features=features,
            predictions=predictions,
            league=fixture["league"],
            state=learning_state,
            parameters=parameters.get("CHAOS X"),
        )

        if prediction["engine"] != "CHAOS X":
            raise ValueError(
                "Engine identity mismatch"
            )

        if not check_prediction(prediction):
            raise ValueError(
                "Invalid CHAOS prediction"
            )

        predictions["CHAOS X"] = prediction

        engine_health["CHAOS X"] = (
            "OK" if len(predictions) == len(ENGINES)
            else "DEGRADED"
        )

    except Exception as error:
        errors["CHAOS X"] = str(error)
        engine_health["CHAOS X"] = "ERROR"

    complete = (
        len(predictions) == len(ENGINES)
        and not errors
    )

    return {
        "match": fixture,
        "features": features,
        "predictions": predictions,
        "errors": errors,
        "engine_health": engine_health,
        "complete": complete,
        "status": (
            "OK" if complete
            else "PARTIAL" if predictions
            else "FAILED"
        ),
    }


def run_all(
    history,
    fixtures,
    learning_state=None,
    parameters=None,
):
    results = []

    summary = {
        name: {
            "success": 0,
            "errors": 0,
            "degraded": 0,
        }
        for name in ENGINES
    }

    for fixture in fixtures:
        try:
            result = run_match(
                history,
                fixture,
                learning_state,
                parameters,
            )

        except Exception as error:
            result = {
                "match": fixture,
                "predictions": {},
                "errors": {
                    "FEATURES": str(error)
                },
                "engine_health": {
                    name: "ERROR"
                    for name in ENGINES
                },
                "complete": False,
                "status": "FAILED",
            }

        results.append(result)

        for name in ENGINES:
            status = result[
                "engine_health"
            ].get(name)

            if status == "OK":
                summary[name]["success"] += 1

            elif status == "DEGRADED":
                summary[name]["degraded"] += 1

            else:
                summary[name]["errors"] += 1

    return {
        "matches": results,
        "engine_summary": summary,
        "total_matches": len(fixtures),
        "complete_matches": sum(
            r["complete"] for r in results
        ),
        "partial_matches": sum(
            r["status"] == "PARTIAL"
            for r in results
        ),
        "failed_matches": sum(
            r["status"] == "FAILED"
            for r in results
        ),
    }
