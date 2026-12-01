# DUNYA VERI MERKEZI V1
# Mac ve skor dogrulama modulu

import re
import unicodedata
from datetime import datetime, timezone


PASIF_ARSIV_LIGLERI = frozenset({"rou.1", "rus.1", "fin.1"})


def pasif_arsiv_ligi(kod):
    return isinstance(kod, str) and kod.strip().lower() in PASIF_ARSIV_LIGLERI


def normalize(deger):
    metin = str(deger or "").strip().casefold()
    metin = metin.replace("ı", "i")
    metin = unicodedata.normalize("NFKD", metin)
    metin = "".join(
        c for c in metin
        if not unicodedata.combining(c)
    )
    return re.sub(r"[^a-z0-9]+", " ", metin).strip()


def tarih_dogrula(deger, sadece_tarih=False):
    try:
        metin = str(deger).strip()

        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", metin):
            if sadece_tarih:
                return datetime.strptime(
                    metin, "%Y-%m-%d"
                ).date()
            return None

        tarih = datetime.fromisoformat(
            metin.replace("Z", "+00:00")
        )

        if tarih.tzinfo is None:
            return None

        return tarih.astimezone(timezone.utc)

    except (ValueError, TypeError):
        return None


def skor_dogrula(deger):
    if isinstance(deger, bool):
        return False

    return isinstance(deger, int) and 0 <= deger <= 99

def sezon_dogrula(deger):
    if not isinstance(deger, str):
        return False

    if re.fullmatch(r"[0-9]{4}", deger):
        return True

    if re.fullmatch(r"[0-9]{4}-[0-9]{2}", deger):
        baslangic = int(deger[:4])
        bitis = int(deger[-2:])
        return (baslangic + 1) % 100 == bitis

    return False
def mac_dogrula(mac):
    hatalar = []

    if not isinstance(mac, dict):
        return False, ["GECERSIZ_KAYIT"]
    if "sezon" in mac:
        if not sezon_dogrula(mac["sezon"]):
            hatalar.append("GECERSIZ_SEZON")
    zorunlu = [
        "lig_kodu",
        "ev_sahibi",
        "deplasman",
        "tarih",
        "kaynak",
        "durum"
    ]

    for alan in zorunlu:
        if not mac.get(alan):
            hatalar.append("EKSIK_" + alan.upper())

    ev = normalize(mac.get("ev_sahibi"))
    dep = normalize(mac.get("deplasman"))

    if not ev or not dep:
        hatalar.append("GECERSIZ_TAKIM")

    if ev and ev == dep:
        hatalar.append("AYNI_TAKIM")

    durum = str(mac.get("durum", "")).upper()
    now = datetime.now(timezone.utc)

    tarih = tarih_dogrula(
        mac.get("tarih"),
        sadece_tarih=(durum == "FINISHED")
    )

    if tarih is None:
        hatalar.append("GECERSIZ_TARIH")

    if durum not in ("FINISHED", "SCHEDULED"):
        hatalar.append("GECERSIZ_DURUM")

    if durum == "FINISHED":
        if isinstance(tarih, datetime):
            if tarih > now:
                hatalar.append("GELECEK_TARIHLI_SONUC")
        elif tarih is not None:
            if tarih >= now.date():
                hatalar.append("GELECEK_TARIHLI_SONUC")

        if not skor_dogrula(mac.get("ev_gol")):
            hatalar.append("GECERSIZ_EV_SKORU")

        if not skor_dogrula(mac.get("dep_gol")):
            hatalar.append("GECERSIZ_DEP_SKORU")

    if durum == "SCHEDULED":
        if tarih and tarih <= now:
            hatalar.append("ESKI_FIKSTUR")

        if (
            mac.get("ev_gol") is not None
            or mac.get("dep_gol") is not None
        ):
            hatalar.append("FIKSTURDE_SKOR_VAR")

    return not hatalar, hatalar


def mac_anahtari(mac):
    tarih = tarih_dogrula(
        mac.get("tarih"),
        sadece_tarih=True
    )

    if isinstance(tarih, datetime):
        tarih = tarih.date()

    gun = tarih.isoformat() if tarih else ""

    return "|".join([
        normalize(mac.get("lig_kodu")),
        gun,
        normalize(mac.get("ev_sahibi")),
        normalize(mac.get("deplasman"))
    ])


def kayitlari_dogrula(maclar):
    kabul = {}
    reddedilen = []
    cakismalar = []
    karantina = set()
    tekrar = 0

    for mac in maclar:
        gecerli, hatalar = mac_dogrula(mac)

        if not gecerli:
            reddedilen.append({
                "mac": mac,
                "hatalar": hatalar
            })
            continue

        anahtar = mac_anahtari(mac)

        if anahtar in karantina:
            reddedilen.append({
                "mac": mac,
                "hatalar": ["KARANTINADA"]
            })
            continue

        if anahtar in kabul:
            eski = kabul[anahtar]

            eski_skor = (
                eski.get("ev_gol"),
                eski.get("dep_gol")
            )

            yeni_skor = (
                mac.get("ev_gol"),
                mac.get("dep_gol")
            )

            eski_tarih = tarih_dogrula(eski["tarih"])
            yeni_tarih = tarih_dogrula(mac["tarih"])

            tarih_cakismasi = (
                eski_tarih is not None
                and yeni_tarih is not None
                and eski_tarih != yeni_tarih
            )

            if (
                eski_skor != yeni_skor
                or eski["durum"] != mac["durum"]
                or tarih_cakismasi
                or (
                    eski.get("sezon")
                    and mac.get("sezon")
                    and eski["sezon"][:4] != mac["sezon"][:4]
                )
            ):
                cakismalar.append({
                    "anahtar": anahtar,
                    "birinci": eski,
                    "ikinci": mac
                })

                karantina.add(anahtar)
                del kabul[anahtar]

            else:
                tekrar += 1

            continue

        kabul[anahtar] = mac

    return {
        "toplam": len(maclar),
        "gecerli": len(kabul),
        "reddedilen": len(reddedilen),
        "tekrar": tekrar,
        "cakisma": len(cakismalar),
        "maclar": list(kabul.values()),
        "hatalar": reddedilen,
        "cakismalar": cakismalar
    }
