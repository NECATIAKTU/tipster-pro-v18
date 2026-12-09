"""OLYMPUS LAB - Mathematical DNA center."""

from . import (
    zeus_x,
    athena_x,
    apollo_x,
    odin_x,
    hades_x,
    chaos_x,
)


MODELS = (
    zeus_x,
    athena_x,
    apollo_x,
    odin_x,
    hades_x,
    chaos_x,
)


DNA = {
    "ZEUS X": {
        "family": "Statistical Probability",
        "method": "Shrinkage + Poisson",
        "formula": "lambda = A^w * D^(1-w)",
        "parameters": {
            "prior_strength": 5.0,
            "venue_weight": 0.55,
            "attack_weight": 0.50,
        },
        "focus": "Hucum ve savunma dengesi",
    },

    "ATHENA X": {
        "family": "Relative Team Strength",
        "method": "Relative Strength + Poisson + xG/xGA",
        "formula": "lambda = (1-w)*L*A*D + w*xG",
        "parameters": {
            "prior_strength": 8.0,
            "venue_weight": 0.65,
            "form_weight": 0.25,
            "xg_weight": 0.40,
        },
        "focus": "Takim gucu, saha avantaji ve xG/xGA",
        "xg_supported": True,
        "xg_connected": False,
    },


    "APOLLO X": {
        "family": "Adaptive Goal Distribution",
        "method": "Negative Binomial / Poisson",
        "formula": "Var(G) = mu + alpha * mu^2",
        "parameters": {
            "prior_strength": 6.0,
            "variance_weight": 0.50,
        },
        "focus": "Gol dagilimi ve varyans",
    },

    "ODIN X": {
        "family": "Bayesian Mathematics",
        "method": "Gamma-Poisson Predictive",
        "formula": "E(lambda) = alpha / beta",
        "parameters": {
            "prior_strength": 7.0,
            "venue_weight": 0.70,
        },
        "focus": "Belirsizlik ve Bayes analizi",
    },

    "HADES X": {
        "family": "Anomaly and Regime Analysis",
        "method": "Poisson Mixture",
        "formula": "P = 0.25L + 0.50N + 0.25H",
        "parameters": {
            "prior_strength": 6.0,
            "sensitivity": 0.50,
        },
        "focus": "Gol anomalileri ve rejim degisimi",
    },

    "CHAOS X": {
        "family": "Adaptive Hybrid Intelligence",
        "method": "Loss Weighted Ensemble",
        "formula": "w_i = exp(-T * loss_i) / Z",
        "parameters": {
            "temperature": 4.0,
        },
        "focus": "Motorlarin ogrenilmis agirliklari",
    },
}


def build_math_dna(parameters=None):
    parameters = parameters or {}
    engines = []

    for model in MODELS:
        name = model.NAME
        dna = DNA[name]

        defaults = dict(dna["parameters"])
        active = dict(defaults)

        overrides = parameters.get(name, {})

        if isinstance(overrides, dict):
            for key, value in overrides.items():
                if key in defaults:
                    active[key] = value

        changes = {}

        for key in defaults:
            if active[key] != defaults[key]:
                changes[key] = {
                    "original": defaults[key],
                    "current": active[key],
                }

        engines.append({
            "engine": name,
            "version": model.VERSION,
            "family": dna["family"],
            "method": dna["method"],
            "formula": dna["formula"],
            "focus": dna["focus"],
            "default_parameters": defaults,
            "active_parameters": active,
            "parameter_changes": changes,
            "modified": bool(changes),
            "xg_supported": dna.get(
                "xg_supported", False
            ),
            "xg_connected": dna.get(
                "xg_connected", False
            ),

            "score_distribution": True,
            "goal_lines": [
                1.5, 2.5, 3.5,
                4.5, 5.5, 6.5
            ],
        })

    return {
        "laboratory": "OLYMPUS LAB",
        "center": "MATEMATIK DNA",
        "engine_count": len(engines),
        "engines": engines,
    }
