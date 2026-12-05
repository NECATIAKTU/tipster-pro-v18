import argparse
import json
from pathlib import Path
from datetime import datetime, timezone

import derin_veri_v1 as v1
import derin_veri_xg_v2 as v2
import derin_veri_v3 as v3


def build_bridge(report):
    return {
        "version": "DERIN-VERI-KOPRUSU",
        "analysis_connected": True,
        "probabilities_modified": False,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "source": report.get("source"),
        "source_url": report.get("source_url"),
        "xg_matches": report.get("xg_matches", 0),
        "latest_xg": report.get("latest_xg"),
        "espn_coverage": report.get("espn_coverage", {}),
        "team_profiles": report.get("team_profiles", []),
        "upcoming": report.get("upcoming", []),
        "paired_metrics": report.get("paired_metrics", {}),
        "missing_data_policy": "KEEP_ORIGINAL_MODEL"
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    source = Path(args.input)
    output = Path(args.output)

    if output.name != "derin_veri_ortak.json":
        raise ValueError("Invalid output filename")

    if source.resolve() == output.resolve():
        raise ValueError("Source and output must differ")

    report = json.loads(source.read_text(encoding="utf-8"))

    if report.get("version") != "DERIN-VERI-V3-SHADOW":
        raise ValueError("Invalid V3 report")

    if not report.get("xg_matches"):
        raise ValueError("No valid xG data")

    result = build_bridge(report)
    output.parent.mkdir(parents=True, exist_ok=True)

    tmp = output.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8"
    )
    tmp.replace(output)

    print("DERIN VERI V1 V2 V3 BRIDGE OK")
    print("XG MATCHES:", result["xg_matches"])
    print("TEAM PROFILES:", len(result["team_profiles"]))
    print("ORIGINAL PROBABILITIES PROTECTED")


if __name__ == "__main__":
    main()
