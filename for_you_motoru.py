
import json
import math
import argparse
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.request import urlopen
from collections import defaultdict, Counter

from top_elit_motoru import form, valid_history, calibration as build_calibration, rank

VERSION = "FOR-YOU-V1.1"
LONDON = ZoneInfo("Europe/London")

SYSTEMS = [
    "ANA MOTOR V18",
    "ASLAN MODU",
    "PUSULA X",
    "ATLAS X",
    "MATRIX X",
    "TEMPO X",
    "MERSIN LAB",
    "TOP ELIT",
    "YILDIZ TAHMIN",
    "FIRSAT TAHMIN",
    "GOL KESIF",
]

LINES = (1.5, 2.5, 3.5, 4.5, 5.5, 6.5)


def utc(value):
    try:
        d = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError, TypeError):
        return None


def read(path):
    return json.loads(
        Path(path).read_text(encoding="utf-8")
    )


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(
            data, ensure_ascii=False,
            indent=2, allow_nan=False
        ),
        encoding="utf-8"
    )
    tmp.replace(path)


def periods(now):
    today = now.astimezone(LONDON).date()
    monday = today - timedelta(days=today.weekday())
    output = []

    for week in (0, 7):
        start = monday + timedelta(days=week)
        for name, a, b in (
            ("CUMARTESI", 5, 5),
            ("PAZAR", 6, 6),
            ("PAZARTESI-SALI-CARSAMBA", 0, 2),
            ("PERSEMBE-CUMA", 3, 4),
        ):
            first = start + timedelta(days=a)
            last = start + timedelta(days=b)

            if last >= today and first <= today + timedelta(days=7):
                output.append((name, first, last))

    return output


def collect(site, now, math_data=None):
    site = Path(site)
    pools = defaultdict(list)
    health = []

    panel = read(site / "panel_tahminler.json")
    results = read(site / "v18_dogrulanan_sonuclar.json")

    matches = {}
    conflicts = set()
    for r in panel.get("tahminler", []):
        if not isinstance(r, dict) or not r.get("id"):
            continue
        ident = str(r["id"])
        if ident in matches and matches[ident] != r:
            conflicts.add(ident)
        matches.setdefault(ident, r)
    for ident in conflicts:
        matches.pop(ident, None)
        health.append("Celiskili panel kimligi: " + ident)

    def add(system, ident, line, probability, locked, source_date=None, source_label=None):
        ident = str(ident)
        m = matches.get(ident)

        if m is None:
            return

        t = utc(m.get("tarih"))
        lock = utc(locked)
        made = utc(m.get("hesaplama_zamani_utc"))
        panel_lock = utc(m.get("kilit_zamani_utc"))
        if not t or not made or not panel_lock or not made <= panel_lock <= now < t:
            return
        if source_date is not None and utc(source_date) != t:
            return

        try:
            line = float(line)
            probability = float(probability)
        except (ValueError, TypeError):
            return

        if (
            not t or not lock
            or not lock <= now < t
            or line not in LINES
            or not math.isfinite(probability)
            or not 0 <= probability <= 100
        ):
            return

        if system == "YILDIZ TAHMIN":
            if line < 2.5 or probability < 65:
                return

        if system == "GOL KESIF" and line < 3.5:
            return

        if system == "FIRSAT TAHMIN" and line < 2.5:
            return

        pools[system].append({
            "id": ident,
            "mac": (
                m.get("ev_sahibi", "")
                + " - "
                + m.get("deplasman", "")
            ),
            "lig": m.get("lig", ""),
            "tarih": t.isoformat(),
            "cizgi": line,
            "yuzde": probability,
            "kaynak_kilit": lock.isoformat(),
            "kaynak": source_label or system,
        })

    for ident, m in matches.items():
        for line in LINES:
            p = (m.get("olasiliklar") or {}).get(
                f"{line:.1f}_ust"
            )
            add(
                SYSTEMS[0], ident, line, p,
                m.get("kilit_zamani_utc")
            )

    def optional(name):
        try:
            return read(site / name)
        except (OSError, ValueError) as exc:
            health.append(f"{name}: {exc}")
            return {}

    aslan = optional("aslan_dogrulanan_sonuclar.json")

    for r in aslan.get("kayitlar", []):
        add(
            SYSTEMS[1],
            r.get("id"),
            r.get("gol_cizgisi"),
            r.get("model_yuzdesi"),
            r.get("kilit_zamani_utc"), r.get("tarih") or ""
        )

    try:
        url = (
            "https://raw.githubusercontent.com/"
            "NECATIAKTU/mersin-lab/main/"
            "mersin_tahmin_arsivi.json"
        )

        if math_data is None:
            with urlopen(url, timeout=20) as response:
                data = json.load(response)
        else:
            data = math_data
        if not isinstance(data, dict):
            raise ValueError("MERSIN kaynak bicimi gecersiz")

        rows = data.get("maclar") or []

        if isinstance(rows, dict):
            rows = list(rows.values())

        math_names = [
            ("PUSULA X", SYSTEMS[2]),
            ("ATLAS X", SYSTEMS[3]),
            ("MATRIX X", SYSTEMS[4]),
            ("TEMPO X", SYSTEMS[5]),
            ("MERSIN", SYSTEMS[6]),
        ]

        if not isinstance(rows, list):
            raise ValueError("MERSIN maclar bicimi gecersiz")
        for r in rows:
            if not isinstance(r, dict):
                continue
            ident = str(r.get("id", ""))

            if "|" not in ident:
                ident = str(r.get("lig")) + "|" + ident

            if ident not in matches:
                continue

            if utc(r.get("tarih")) != utc(
                matches[ident].get("tarih")
            ):
                continue

            motors = r.get("motorlar")
            if not isinstance(motors, dict):
                continue
            for source, system in math_names:
                values = motors.get(source) or {}
                if not isinstance(values, dict):
                    continue

                for line in LINES:
                    add(
                        system, ident, line,
                        values.get(str(line)),
                        r.get("kilit_zamani"), r.get("tarih") or ""
                    )

    except Exception as exc:
        health.append("MERSIN veri kaynagi: " + str(exc))

    elite = optional("top_elit_panel.json")

    for pub in elite.get("yayinlar", []):
        locked = pub.get("zaman")
        lists = pub.get("listeler", {})

        for key in (
            "top5", "top10", "top20",
            "hazir4", "hazir8",
            "hazir12", "hazir15"
        ):
            for r in lists.get(key, []):
                add(
                    SYSTEMS[7],
                    r.get("id"),
                    r.get("cizgi"),
                    r.get("model_yuzdesi"),
                    locked, r.get("tarih") or ""
                )

        for line in LINES[1:]:
            for r in lists.get("star" + str(line), []):
                calibration = r.get("kalibrasyon_tahmini")

                if (
                    isinstance(calibration, (int, float))
                    and calibration >= 65
                ):
                    add(
                        SYSTEMS[8],
                        r.get("id"),
                        r.get("cizgi"),
                        r.get("model_yuzdesi"),
                        locked, r.get("tarih") or ""
                    )

    special = optional("ozel_tahmin_arsivi_v2.json")

    for r in special.get("kayitlar", []):
        system = {
            "opp": SYSTEMS[9],
            "discover": SYSTEMS[10]
        }.get(r.get("bolum"))

        if system:
            add(
                system,
                r.get("id"),
                r.get("cizgi"),
                r.get("yuzde"),
                r.get("kilit"), r.get("tarih") or ""
            )

    # FOR YOU-only expanded candidate pool; identical source policies, no TOP quota.
    stats = build_calibration(results.get("kayitlar", []), now)
    for ident, m in matches.items():
        t = utc(m.get("tarih"))
        made = utc(m.get("hesaplama_zamani_utc"))
        lock = utc(m.get("kilit_zamani_utc"))
        if not t or not made or not lock or not made <= lock <= now < t:
            continue
        if not m.get("ev_sahibi") or not m.get("deplasman"):
            continue
        probs = m.get("olasiliklar") or {}
        if not isinstance(probs, dict):
            continue
        for line in LINES[1:]:
            candidate = rank(m, line, stats)
            if candidate and min(candidate["model_yuzdesi"], candidate["kalibrasyon_tahmini"]) >= 65:
                add(SYSTEMS[8], ident, line, candidate["model_yuzdesi"], lock.isoformat(), m["tarih"], "TOP ELIT kurali / tam havuz")
        if str(m.get("lig_kodu", "")).startswith("uefa."):
            continue
        if m.get("kilitli_secim") != "2.5 UST":
            add(SYSTEMS[9], ident, 2.5, probs.get("2.5_ust"), lock.isoformat(), m["tarih"], "FIRSAT kurali / tam havuz")
        add(SYSTEMS[10], ident, 3.5, probs.get("3.5_ust"), lock.isoformat(), m["tarih"], "GOL KESIF kurali / tam havuz")

    return pools, matches, results, health


def analyse(row, match):
    detail, signals, warnings = form(
        match, row["cizgi"]
    )

    p = row["yuzde"]
    adjustment = 0.0

    if signals:
        adjustment = sum(
            weight * (value - p)
            for weight, value in signals
        ) / max(2, len(signals)) * 0.18

    if len(detail) == 2:
        home = detail["ev"]["10"]
        away = detail["dep"]["10"]

        attack = (
            home["attigi"] + away["yedigi"]
            + away["attigi"] + home["yedigi"]
        ) / 2

        adjustment += max(
            -3, min(
                3,
                (attack - row["cizgi"] - 0.5) * 1.5
            )
        )

    missing = [
        "Kaleci bireysel performansi",
        "Forvet ve savunma eksiklikleri",
        "Sakat ve cezali oyuncular",
        "Muhtemel ilk 11",
        "xG ve xGA",
        "Puan ihtiyaci",
        "Taktik ve teknik direktor",
        "Dinlenme suresi",
        "Ilk ve ikinci yari gol verileri",
        "Sistem bazli kalibrasyon",
    ]

    return {
        **row,
        "secim_puani": round(
            max(0, min(100, p + adjustment)), 2
        ),
        "form": detail,
        "uyarilar": warnings,
        "eksik_veri": missing,
        "sonuc": "BEKLIYOR",
        "skor": None,
    }


def select(rows, matches, first, last, now):
    candidates = {}

    for row in rows:
        t = utc(row["tarih"])

        source_lock = utc(row.get("kaynak_kilit"))
        if not t or not source_lock or not source_lock <= now < t:
            continue

        local_date = t.astimezone(LONDON).date()

        if not first <= local_date <= last:
            continue

        if row["yuzde"] < (
            75 if row["cizgi"] == 1.5 else 65
        ):
            continue

        r = analyse(row, matches[row["id"]])

        key = row["id"]
        old = candidates.get(key)

        if old is None or (
            r["secim_puani"], r["cizgi"]
        ) > (
            old["secim_puani"], old["cizgi"]
        ):
            candidates[key] = r

    ranked = sorted(
        candidates.values(),
        key=lambda r: (
            -r["secim_puani"],
            utc(r["tarih"]),
            r["id"]
        )
    )

    return sorted(
        ranked[:2],
        key=lambda r: utc(r["tarih"])
    )


def update_results(archive, results, now):
    scores = defaultdict(set)

    for r in results.get("kayitlar", []):
        if not valid_history(r):
            continue

        m = r.get("mac", {})
        s = r.get("sonuc", {})

        if utc(r.get("sonuc_dogrulama_zamani_utc")) > now:
            continue

        home = s.get("ev_gol")
        away = s.get("dep_gol")

        if (
            type(home) is not int
            or type(away) is not int
            or min(home, away) < 0
        ):
            continue

        key = (
            str(r.get("kimlik")),
            utc(m.get("tarih"))
        )

        scores[key].add((home, away))

    for pub in archive["yayinlar"]:
        for row in pub["rows"]:
            locked = utc(row.get("secim_kilit") or pub.get("kilit"))
            t = utc(row["tarih"])

            if not locked or not t or not locked < t <= now:
                continue

            values = scores.get((row["id"], t), set())

            if len(values) != 1:
                continue

            home, away = next(iter(values))
            score = f"{home}-{away}"

            if row["sonuc"] in ("DOGRU", "YANLIS"):
                if row.get("skor") != score:
                    row["skor_uyarisi"] = "SKOR CELISKISI"
                continue

            row["skor"] = score
            row["sonuc"] = (
                "DOGRU"
                if home + away > row["cizgi"]
                else "YANLIS"
            )

            row["sonuc_kayit"] = now.isoformat()


def publish(archive, pools, matches, now, health):
    existing = {p["key"]: p for p in archive["yayinlar"]}
    for name, first, last in periods(now):
        for system in SYSTEMS:
            key = f"{first}|{name}|{system}"
            old = existing.get(key)
            used = {r["id"] for r in old["rows"]} if old else set()
            remaining = 2 - len(used)
            if remaining <= 0:
                continue
            rows = select([r for r in pools[system] if r["id"] not in used], matches, first, last, now)
            rows = sorted(rows, key=lambda r: (-r["secim_puani"], utc(r["tarih"]), r["id"]))[:remaining]
            for row in rows:
                row["secim_kilit"] = now.isoformat()
                row["secim_surum"] = VERSION
            if rows:
                if old is None:
                    old = {"key": key, "sistem": system, "donem": name, "baslangic": str(first), "bitis": str(last), "kilit": now.isoformat(), "surum": VERSION, "rows": []}
                    archive["yayinlar"].append(old)
                    existing[key] = old
                old["rows"].extend(rows)
                old["rows"].sort(key=lambda r: (utc(r["tarih"]), r["id"]))
            total = len(used) + len(rows)
            if total < 2:
                health.append(f"{key}: {total}/2 uygun aday (esik korunuyor)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", default="site")
    parser.add_argument(
        "--archive",
        default="for_you_arsiv.json"
    )
    args = parser.parse_args()

    now = datetime.now(timezone.utc)
    path = Path(args.archive)

    archive = read(path) if path.exists() else {
        "surum": VERSION,
        "yayinlar": []
    }

    pools, matches, results, health = collect(
        args.site, now
    )

    publish(archive, pools, matches, now, health)

    update_results(archive, results, now)

    archive["motor_surum"] = VERSION
    archive["guncelleme"] = now.isoformat()
    archive["saglik"] = health

    all_rows = [
        r
        for p in archive["yayinlar"]
        for r in p["rows"]
    ]

    archive["sayaclar"] = dict(
        Counter(r["sonuc"] for r in all_rows)
    )

    write(path, archive)
    write(
        Path(args.site) / "for_you_arsiv.json",
        archive
    )

    print(
        "FOR YOU:",
        len(archive["yayinlar"]),
        "liste,",
        len(all_rows),
        "tahmin kaydi"
    )


if __name__ == "__main__":
    main()
