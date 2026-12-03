import argparse
import json
import math
from pathlib import Path
from datetime import datetime, timezone


def utc(value):
    dt = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )
    if dt.tzinfo is None:
        raise ValueError("UTC gerekli")
    return dt.astimezone(timezone.utc)


def probability(row, line):
    value = row.get(
        "olasiliklar", {}
    ).get(line + "_ust")

    if type(value) not in (int, float):
        return None

    if not math.isfinite(value):
        return None

    if not 0 <= value <= 100:
        return None

    return value


def locked_line(row):
    choice = row.get(
        "kilitli_secim", ""
    )

    for i in range(1, 7):
        line = f"{i}.5"
        if choice == line + " UST":
            return line

    return None


def produce(panel, archive, now):
    if archive.get("version") != 2:
        raise ValueError("Arsiv surumu")

    rows = []
    identities = {}
    conflicts = set()

    for row in panel["tahminler"]:
        if str(row.get(
            "lig_kodu", ""
        )).startswith("uefa."):
            continue

        try:
            start = utc(row["tarih"])
            made = utc(
                row["hesaplama_zamani_utc"]
            )
            locked = utc(
                row["kilit_zamani_utc"]
            )

            if not made <= locked <= now < start:
                continue

            if not isinstance(row.get("id"), str) or not row["id"].strip():
                continue
            if not all(isinstance(row.get(k), str) and row[k].strip() for k in ("ev_sahibi", "deplasman")):
                continue

        except (ValueError, KeyError, TypeError, AttributeError):
            continue

        key = row["id"]
        if key in identities and identities[key] != row:
            conflicts.add(key)
        identities.setdefault(key, row)

    rows = [row for key, row in identities.items() if key not in conflicts]

    stars = []
    opportunities = []
    discoveries = []

    for row in rows:
        line = locked_line(row)

        if line:
            p = probability(row, line)
            if p is not None:
                stars.append((row, line, p))

        p = probability(row, "2.5")

        if line != "2.5" and p is not None:
            opportunities.append(
                (row, "2.5", p)
            )

        p = probability(row, "3.5")

        if p is not None:
            discoveries.append(
                (row, "3.5", p)
            )

    sections = {
        "star": sorted(
            stars,
            key=lambda x: (-x[2], utc(x[0]["tarih"]), x[0]["id"])
        )[:20],

        "opp": sorted(
            opportunities,
            key=lambda x: (-x[2], utc(x[0]["tarih"]), x[0]["id"])
        )[:20],

        "discover": sorted(
            discoveries,
            key=lambda x: (-x[2], utc(x[0]["tarih"]), x[0]["id"])
        )[:30]
    }

    records = list(archive["kayitlar"])

    seen = {
        (r["bolum"], r["id"])
        for r in records
    }

    added = 0

    for section, selections in sections.items():
        for row, line, p in selections:

            key = (section, row["id"])

            if key in seen:
                continue

            records.append({
                "bolum": section,
                "id": row["id"],
                "lig": row.get("lig", ""),
                "mac": (
                    row["ev_sahibi"] + " - " +
                    row["deplasman"]
                ),
                "tarih": row["tarih"],
                "cizgi": line,
                "yuzde": p,
                "kilit": now.isoformat()
            })

            seen.add(key)
            added += 1

    return {
        "version": 2,
        "guncelleme_utc": now.isoformat(),
        "kayitlar": records
    }, added


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("panel")
    parser.add_argument("arsiv")

    args = parser.parse_args()

    panel = json.loads(
        Path(args.panel).read_text(
            encoding="utf-8"
        )
    )

    path = Path(args.arsiv)

    if path.exists():
        archive = json.loads(
            path.read_text(encoding="utf-8")
        )
    else:
        archive = {
            "version": 2,
            "kayitlar": []
        }

    result, added = produce(
        panel,
        archive,
        datetime.now(timezone.utc)
    )

    tmp = path.with_suffix(".tmp")

    tmp.write_text(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2
        ) + "\n",
        encoding="utf-8"
    )

    tmp.replace(path)

    print("YENI KAYIT:", added)

    for section in (
        "star", "opp", "discover"
    ):
        count = sum(
            r["bolum"] == section
            for r in result["kayitlar"]
        )

        print(section, "ARSIV:", count)

    print("OZEL TAHMIN ARSIVI OK")


if __name__ == "__main__":
    main()
