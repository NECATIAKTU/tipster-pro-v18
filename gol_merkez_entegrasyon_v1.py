import argparse
import json

from pathlib import Path
from datetime import datetime, timezone
from tempfile import TemporaryDirectory

from gol_analiz_merkezi import audit
from yuksek_gol_radari_v1 import radar

from kalici_veri_bankasi_v2 import (
    BANKA,
    SURUM as BANKA_SURUM,
    guncelle
)
    
    


from dunya_ligleri_merkezi_v1 import build
from motor_karsilastirma_merkezi_v1 import compare

from v18_lig_kapsam_denetimi import (
    read_league_registry
)


SURUM = "GOL MERKEZ ENTEGRASYON V1"

def arsiv_motor_verisi(archive):
    records = []

    for r in archive:
        try:
            if r["durum"] != "DOGRULANDI":
                continue

            m = r["mac"]
            alternatif = m.get("alternatif_tahmin")

            if not isinstance(alternatif, dict):
                continue

            temel = {
                "id": r["kimlik"],
                "lig_kodu": m["lig_kodu"],
                "tarih": m["tarih"],
                "hesaplama_zamani_utc":
                    m["hesaplama_zamani_utc"],
                "durum": "DOGRULANDI",
                "toplam_gol":
                    r["sonuc"]["toplam_gol"]
            }

            records.extend([
                {
                    **temel,
                    "motor": "V18",
                    "olasiliklar": r["olasiliklar"]
                },
                {
                    **temel,
                    "motor": "NEGATIF_BINOM",
                    "olasiliklar": alternatif
                }
            ])

        except (KeyError, TypeError, AttributeError):
            continue

    return records
def run(archive, registry, motor_records=None):

    if not isinstance(archive, list):
        raise ValueError("Gecersiz arsiv")

    now = datetime.now(timezone.utc)

    reports = {}
    errors = {}

    def execute(name, task):

        try:

            reports[name] = task()

        except Exception as exc:

            errors[name] = {
                "hata": type(exc).__name__,
                "aciklama": str(exc)
            }

    execute(
        "gol_analizi",
        lambda: audit(archive)
    )

    execute(
        "yuksek_gol_radari",
        lambda: radar(archive, now)
    )

    def database_report():
        existing = []
        path = Path(BANKA)

        if path.exists():
            old = json.loads(
                path.read_text(encoding="utf-8")
            )

            if old["surum"] != BANKA_SURUM:
                raise ValueError("Banka surumu hatali")

            existing = old["maclar"]

        result = guncelle(archive, existing)

        if result["celiskili_mac"]:
            raise ValueError("Celiskili banka kayitlari")

        result["depolama"] = "KALICI_V2_OKUMA"

        return result

    execute(
        "veri_bankasi",
        database_report
    )

    execute(
        "dunya_ligleri",
        lambda: build(
            registry, archive
        )
    )

    if motor_records is None:
        motor_records = arsiv_motor_verisi(archive)

    if motor_records:
        execute(
            "motor_karsilastirma",
            lambda: compare(motor_records)
        )
    else:
        reports["motor_karsilastirma"] = {
            "durum": "ORTAK_VERI_BEKLENIYOR"
        }

    return {
        "surum": SURUM,
        "tarih_utc": now.isoformat(),
        "arsiv_kayit_sayisi": len(archive),
        "durum": (
            "HATA_VAR"
            if errors
            else "RAPOR_HAZIR"
        ),
        "raporlar": reports,
        "hatalar": errors,
        "ana_motor_degisti": False
    }


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--arsiv",
        default="v18_tahmin_arsivi.json"
    )

    parser.add_argument(
        "--motor-verisi",
        default=None
    )

    parser.add_argument(
        "--cikti",
        default="gol_merkez_raporu_v1.json"
    )

    args = parser.parse_args()

    source = Path(args.arsiv)
    target = Path(args.cikti)

    if target.exists():
        raise FileExistsError(
            "Mevcut dosya korunuyor"
        )

    archive = json.loads(
        source.read_text(
            encoding="utf-8"
        )
    )

    registry = read_league_registry(
        "fikstur_yeni.py"
    )

    motor_records = None

    if args.motor_verisi:

        motor_records = json.loads(
            Path(args.motor_verisi).read_text(
                encoding="utf-8"
            )
        )

        if not isinstance(motor_records, list):
            raise ValueError(
                "Gecersiz motor verisi"
            )

    report = run(
        archive,
        registry,
        motor_records
    )

    with target.open(
        "x", encoding="utf-8"
    ) as f:

        json.dump(
            report,
            f,
            ensure_ascii=False,
            indent=2
        )

    print("DURUM:", report["durum"])
    print("MODULLER:", list(report["raporlar"]))
    print("HATALAR:", report["hatalar"])

    if report["hatalar"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
