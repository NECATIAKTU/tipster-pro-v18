import argparse
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = (
    "https://site.api.espn.com/apis/site/v2/"
    "sports/soccer/{}/scoreboard"
)

ADAYLAR = {
    "por.2": "Portekiz Liga 2",
    "ned.2": "Hollanda Eerste Divisie",
    "bel.2": "Belcika Challenger Pro League",
    "aut.2": "Avusturya 2 Liga",
    "sui.2": "Isvicre Challenge League",
    "den.2": "Danimarka First Division",
    "swe.2": "Isvec Superettan",
    "nor.2": "Norvec First Division",
    "fin.1": "Finlandiya Veikkausliiga",
    "rou.1": "Romanya SuperLiga",
    "cze.1": "Cekya First League",
    "cro.1": "Hirvatistan HNL",
    "srb.1": "Sirbistan SuperLiga",
    "hun.1": "Macaristan NB I",
    "isl.1": "Izlanda Premier League",
    "jpn.2": "Japonya J2 League",
    "kor.1": "Guney Kore K League 1",
    "kor.2": "Guney Kore K League 2",
    "chn.2": "Cin League One",
    "ksa.1": "Suudi Arabistan Pro League",
    "ind.1": "Hindistan Super League",
    "tha.1": "Tayland League 1",
    "idn.1": "Endonezya Super League",
    "bra.2": "Brezilya Serie B",
    "arg.2": "Arjantin Primera Nacional",
    "usa.2": "ABD USL Championship",
    "mex.2": "Meksika Expansion MX",
    "chi.1": "Sili Primera Division",
    "uru.1": "Uruguay Primera Division",
    "ecu.1": "Ekvador Serie A",
    "per.1": "Peru Liga 1",
    "par.1": "Paraguay Primera Division",
    "bol.1": "Bolivya Primera Division",
    "ven.1": "Venezuela Liga FUTVE",
    "egy.1": "Misir Premier League",
    "mar.1": "Fas Botola",
    "tun.1": "Tunus Ligue 1",
    "alg.1": "Cezayir Ligue 1",
    "aus.2": "Avustralya Alt Lig",
    "aus.w.1": "Avustralya A-League Women"
}
# ==================================================
# AVRUPA VE AMERIKA LIG GENISLETME V1
# Kaynak dogrulama adaylari
# ==================================================

ADAYLAR.update({

    # AVRUPA UST LIGLERI

    "alb.1": "Arnavutluk Super Lig",
    "and.1": "Andorra Primera",
    "arm.1": "Ermenistan Premier Lig",
    "aze.1": "Azerbaycan Premier Lig",
    "blr.1": "Belarus Premier Lig",
    "bih.1": "Bosna Hersek Premier Lig",
    "bul.1": "Bulgaristan First League",
    "cyp.1": "Kibris First Division",
    "est.1": "Estonya Meistriliiga",
    "fro.1": "Faroe Adalari Premier Lig",
    "geo.1": "Gurcistan Erovnuli Liga",
    "gib.1": "Cebelitarik Football League",
    "isr.1": "Israil Premier Lig",
    "kaz.1": "Kazakistan Premier Lig",
    "kos.1": "Kosova Super Lig",
    "lva.1": "Letonya Virsliga",
    "ltu.1": "Litvanya A Lyga",
    "lux.1": "Luksemburg National Division",
    "mlt.1": "Malta Premier Lig",
    "mda.1": "Moldova Super Liga",
    "mne.1": "Karadag First League",
    "mkd.1": "Kuzey Makedonya First League",
    "nir.1": "Kuzey Irlanda Premiership",
    "rus.1": "Rusya Premier Lig",
    "smr.1": "San Marino League",
    "svk.1": "Slovakya First League",
    "svn.1": "Slovenya PrvaLiga",
    "ukr.1": "Ukrayna Premier Lig",
    "wal.1": "Galler Premier Lig",

    # TURKIYE

    "tur.2": "Turkiye 1 Lig",
    "tur.3": "Turkiye 2 Lig",
    "tur.4": "Turkiye 3 Lig",
    "tur.5": "Turkiye BAL",

    # INGILTERE

    "eng.6": "Ingiltere National North South",
    "eng.7": "Ingiltere Regional Premier",
    "eng.8": "Ingiltere Regional Division One",

    # ALMANYA

    "ger.3": "Almanya 3 Liga",
    "ger.4": "Almanya Regionalliga",
    "ger.5": "Almanya Oberliga",

    # ISPANYA

    "esp.3": "Ispanya Primera Federacion",
    "esp.4": "Ispanya Segunda Federacion",
    "esp.5": "Ispanya Tercera Federacion",

    # ITALYA

    "ita.3": "Italya Serie C",
    "ita.4": "Italya Serie D",
    "ita.5": "Italya Eccellenza",

    # FRANSA

    "fra.3": "Fransa National",
    "fra.4": "Fransa National 2",
    "fra.5": "Fransa National 3",

    # HOLLANDA

    "ned.3": "Hollanda Tweede Divisie",
    "ned.4": "Hollanda Derde Divisie",
    "ned.5": "Hollanda Vierde Divisie",

    # PORTEKIZ

    "por.3": "Portekiz Liga 3",
    "por.4": "Portekiz Campeonato",
    "por.5": "Portekiz Bolgesel Ligler",

    # BELCIKA

    "bel.3": "Belcika National 1",
    "bel.4": "Belcika National 2",
    "bel.5": "Belcika National 3",

    # ISVICRE

    "sui.1": "Isvicre Super League",
    "sui.3": "Isvicre Promotion League",
    "sui.4": "Isvicre 1 Liga Classic",
    "sui.5": "Isvicre 2 Liga Interregional",

    # ISVEC

    "swe.3": "Isvec Ettan",
    "swe.4": "Isvec Division 2",
    "swe.5": "Isvec Division 3",

    # NORVEC

    "nor.3": "Norvec Second Division",
    "nor.4": "Norvec Third Division",
    "nor.5": "Norvec Fourth Division",

    # DANIMARKA

    "den.3": "Danimarka Second Division",
    "den.4": "Danimarka Third Division",
    "den.5": "Danimarka Series",

    # AVUSTURYA

    "aut.3": "Avusturya Regionalliga",
    "aut.4": "Avusturya Landesliga",

    # ISKOCYA

    "sco.3": "Iskocya League One",
    "sco.4": "Iskocya League Two",
    "sco.5": "Iskocya Highland Lowland",

    # YUNANISTAN

    "gre.2": "Yunanistan Super League 2",
    "gre.3": "Yunanistan Gamma Ethniki",

    # POLONYA

    "pol.1": "Polonya Ekstraklasa",
    "pol.2": "Polonya I Liga",
    "pol.3": "Polonya II Liga",
    "pol.4": "Polonya III Liga",
    "pol.5": "Polonya IV Liga",

    # IRLANDA

    "irl.1": "Irlanda Premier Division",
    "irl.2": "Irlanda First Division",

    # ROMANYA

    "rou.2": "Romanya Liga 2",
    "rou.3": "Romanya Liga 3",
    "rou.4": "Romanya Liga 4",

    # CEKYA

    "cze.2": "Cekya Second League",
    "cze.3": "Cekya Third League",
    "cze.4": "Cekya Fourth League",

    # HIRVATISTAN

    "cro.2": "Hirvatistan First NL",
    "cro.3": "Hirvatistan Second NL",
    "cro.4": "Hirvatistan Third NL",

    # SIRBISTAN

    "srb.2": "Sirbistan First League",
    "srb.3": "Sirbistan Regional League",

    # MACARISTAN

    "hun.2": "Macaristan NB II",
    "hun.3": "Macaristan NB III",

    # FINLANDIYA

    "fin.2": "Finlandiya Ykkosliiga",
    "fin.3": "Finlandiya Ykkonen",
    "fin.4": "Finlandiya Kakkonen",
    "fin.5": "Finlandiya Kolmonen",

    # IZLANDA

    "isl.2": "Izlanda First Division",
    "isl.3": "Izlanda Second Division",
    "isl.4": "Izlanda Third Division",
    "isl.5": "Izlanda Fourth Division",

    # RUSYA

    "rus.2": "Rusya First League",
    "rus.3": "Rusya Second League",
    "rus.4": "Rusya Alt Lig",

    # UKRAYNA

    "ukr.2": "Ukrayna First League",
    "ukr.3": "Ukrayna Second League",

    # DIGER AVRUPA ALT LIGLERI

    "alb.2": "Arnavutluk First Division",
    "alb.3": "Arnavutluk Second Division",
    "and.2": "Andorra Second Division",
    "arm.2": "Ermenistan First League",
    "aze.2": "Azerbaycan First League",
    "aze.3": "Azerbaycan Second League",
    "blr.2": "Belarus First League",
    "blr.3": "Belarus Second League",
    "bih.2": "Bosna Hersek First League",
    "bih.3": "Bosna Hersek Alt Lig",
    "bul.2": "Bulgaristan Second League",
    "bul.3": "Bulgaristan Third League",
    "cyp.2": "Kibris Second Division",
    "cyp.3": "Kibris Third Division",
    "est.2": "Estonya Esiliiga",
    "est.3": "Estonya Esiliiga B",
    "est.4": "Estonya Second League",
    "fro.2": "Faroe Adalari First Division",
    "fro.3": "Faroe Adalari Second Division",
    "geo.2": "Gurcistan Erovnuli Liga 2",
    "geo.3": "Gurcistan Liga 3",
    "geo.4": "Gurcistan Liga 4",
    "isr.2": "Israil Liga Leumit",
    "isr.3": "Israil Liga Alef",
    "isr.4": "Israil Liga Bet",
    "kaz.2": "Kazakistan First League",
    "kaz.3": "Kazakistan Second League",
    "kos.2": "Kosova First League",
    "kos.3": "Kosova Second League",
    "lva.2": "Letonya First League",
    "lva.3": "Letonya Second League",
    "ltu.2": "Litvanya I Lyga",
    "ltu.3": "Litvanya II Lyga",
    "lux.2": "Luksemburg Division Honour",
    "lux.3": "Luksemburg First Division",
    "mlt.2": "Malta Challenge League",
    "mlt.3": "Malta Amateur League",
    "mda.2": "Moldova Liga 1",
    "mda.3": "Moldova Liga 2",
    "mne.2": "Karadag Second League",
    "mne.3": "Karadag Third League",
    "mkd.2": "Kuzey Makedonya Second League",
    "mkd.3": "Kuzey Makedonya Third League",
    "nir.2": "Kuzey Irlanda Championship",
    "nir.3": "Kuzey Irlanda Intermediate",
    "svk.2": "Slovakya Second League",
    "svk.3": "Slovakya Third League",
    "svk.4": "Slovakya Fourth League",
    "svn.2": "Slovenya Second League",
    "svn.3": "Slovenya Third League",
    "wal.2": "Galler Cymru North South",
    "wal.3": "Galler Ardal Leagues",

    # ==========================================
    # GUNEY AMERIKA
    # ==========================================

    # BREZILYA

    "bra.2": "Brezilya Serie B",
    "bra.3": "Brezilya Serie C",
    "bra.4": "Brezilya Serie D",
    "bra.camp.paulista": "Brezilya Paulista",
    "bra.camp.carioca": "Brezilya Carioca",
    "bra.camp.mineiro": "Brezilya Mineiro",
    "bra.camp.gaucho": "Brezilya Gaucho",
    "bra.camp.baiano": "Brezilya Baiano",
    "bra.camp.paranaense": "Brezilya Paranaense",
    "bra.camp.cearense": "Brezilya Cearense",
    "bra.camp.goiano": "Brezilya Goiano",
    "bra.camp.pernambucano": "Brezilya Pernambucano",
    "bra.camp.catarinense": "Brezilya Catarinense",
    "bra.camp.paraense": "Brezilya Paraense",
    "bra.camp.alagoano": "Brezilya Alagoano",
    "bra.camp.amazonense": "Brezilya Amazonense",
    "bra.camp.capixaba": "Brezilya Capixaba",
    "bra.camp.maranhense": "Brezilya Maranhense",
    "bra.camp.paraibano": "Brezilya Paraibano",
    "bra.camp.potiguar": "Brezilya Potiguar",
    "bra.camp.sergipano": "Brezilya Sergipano",
    "bra.camp.brasiliense": "Brezilya Brasiliense",
    "bra.camp.matogrossense": "Brezilya Mato Grosso",
    "bra.camp.sulmatogrossense": "Brezilya Mato Grosso Sul",
    "bra.camp.acreano": "Brezilya Acreano",
    "bra.camp.amapaense": "Brezilya Amapaense",
    "bra.camp.piauiense": "Brezilya Piauiense",
    "bra.camp.rondoniense": "Brezilya Rondoniense",
    "bra.camp.roraimense": "Brezilya Roraimense",
    "bra.camp.tocantinense": "Brezilya Tocantinense",

    # ARJANTIN

    "arg.2": "Arjantin Primera Nacional",
    "arg.3": "Arjantin Primera B Metropolitana",
    "arg.4": "Arjantin Primera C",
    "arg.tfa": "Arjantin Federal A",

    # KOLOMBIYA

    "col.2": "Kolombiya Primera B",

    # SILI

    "chi.2": "Sili Primera B",
    "chi.3": "Sili Segunda Division",

    # URUGUAY

    "uru.2": "Uruguay Segunda Division",

    # PARAGUAY

    "par.2": "Paraguay Division Intermedia",

    # PERU

    "per.2": "Peru Liga 2",
    "per.3": "Peru Liga 3",

    # EKVADOR

    "ecu.2": "Ekvador Serie B",

    # VENEZUELA

    "ven.2": "Venezuela Segunda Division",

    # BOLIVYA

    "bol.2": "Bolivya Copa Simon Bolivar",

    # ==========================================
    # KUZEY VE ORTA AMERIKA
    # ==========================================

    # ABD

    "usa.2": "ABD USL Championship",
    "usa.3": "ABD USL League One",
    "usa.4": "ABD MLS Next Pro",

    # MEKSIKA

    "mex.2": "Meksika Liga Expansion",
    "mex.3": "Meksika Liga Premier",

    # KANADA

    "can.1": "Kanada Premier League",
    "can.2": "Kanada League1",

    # ORTA AMERIKA

    "crc.1": "Kosta Rika Primera",
    "hon.1": "Honduras Liga Nacional",
    "gua.1": "Guatemala Liga Nacional",
    "pan.1": "Panama Premier League",
    "slv.1": "El Salvador Primera",
    "nic.1": "Nikaragua Liga Primera",
    "blz.1": "Belize Premier League",

})

# AVRUPA VE AMERIKA GENISLETME SONU


def veri_al(kod, baslangic, bitis):
    from urllib.error import HTTPError

    if not re.fullmatch(r"[a-z0-9.]+", kod):
        raise ValueError("Gecersiz lig kodu")

    maclar = {}
    ligler = {}
    hatalar = []
    basarili = 0

    gun = baslangic.date()
    son = bitis.date()

    while gun <= son:
        url = BASE.format(kod) + "?" + urlencode({
            "dates": gun.strftime("%Y%m%d"),
            "limit": 500
        })

        req = Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json"
            }
        )

        try:
            with urlopen(req, timeout=15) as response:
                data = json.load(response)

            if not isinstance(data, dict):
                raise ValueError("Gecersiz JSON")

            if not isinstance(data.get("events"), list):
                raise ValueError("Events listesi yok")

            basarili += 1

            for lig in data.get("leagues", []):
                if lig.get("slug"):
                    ligler[lig["slug"]] = lig

            for mac in data["events"]:
                if mac.get("id"):
                    maclar[str(mac["id"])] = mac

        except HTTPError as exc:
            detay = exc.read(300).decode(
                "utf-8", errors="replace"
            )
            hata = f"HTTP {exc.code}: {detay}"
            hatalar.append(hata)

            if exc.code in (400, 404, 429):
                raise ValueError(f"{kod}: {hata}")

        except Exception as exc:
            hatalar.append(str(exc))

            if basarili == 0 and len(hatalar) >= 3:
                raise ValueError(
                    f"{kod}: {hatalar[-1]}"
                )

        gun += timedelta(days=1)

    if not basarili:
        raise ValueError(
            hatalar[-1] if hatalar else "Veri yok"
        )

    if hatalar:
        raise ValueError(
            f"{kod}: Eksik tarama: {hatalar[0]}"
        )

    return {
        "events": list(maclar.values()),
        "leagues": list(ligler.values())
    }


def mac_gecerli(mac):
    try:
        takimlar = mac["competitions"][0]["competitors"]

        ev = next(
            t for t in takimlar
            if t["homeAway"] == "home"
        )

        dep = next(
            t for t in takimlar
            if t["homeAway"] == "away"
        )

        return bool(
            mac["id"]
            and mac["date"]
            and ev["team"]["displayName"]
            and dep["team"]["displayName"]
        )

    except (KeyError, TypeError, IndexError, StopIteration):
        return False


def skor_gecerli(mac):
    try:
        if not mac["status"]["type"]["completed"]:
            return False

        if not mac_gecerli(mac):
            return False

        takimlar = mac["competitions"][0]["competitors"]

        return len(takimlar) == 2 and all(
            int(t["score"]) >= 0
            for t in takimlar
        )

    except (KeyError, TypeError, ValueError, IndexError):
        return False


def lig_dogrula(kod, ad, now, fetch=veri_al):
    sonuc = {
        "lig_kodu": kod,
        "lig": ad,
        "durum": "DOGRULANMADI",
        "gecmis_mac": 0,
        "gelecek_mac": 0,
        "kaynak_lig_adi": None,
        "aktif_edildi": False,
        "hata": None
    }

    try:
        gecmis = fetch(
            kod,
            now - timedelta(days=30),
            now
        )

        gelecek = fetch(
            kod,
            now,
            now + timedelta(days=14)
        )

        ligler = gecmis.get("leagues") or gelecek.get(
            "leagues", []
        )

        for lig in ligler:
            if lig.get("slug") == kod:
                sonuc["kaynak_lig_adi"] = lig.get("name")
                break

        if not sonuc["kaynak_lig_adi"]:
            sonuc["durum"] = "LIG_KIMLIGI_DOGRULANMADI"
            return sonuc

        eski = {
            str(m["id"]): m
            for m in gecmis["events"]
            if skor_gecerli(m)
        }

        yeni = {}

        for mac in gelecek["events"]:
            if not mac_gecerli(mac):
                continue

            try:
                baslama = datetime.fromisoformat(
                    mac["date"].replace("Z", "+00:00")
                )

                if baslama <= now:
                    continue

                if mac["status"]["type"]["state"] != "pre":
                    continue

                yeni[str(mac["id"])] = mac

            except (KeyError, TypeError, ValueError):
                continue

        sonuc["gecmis_mac"] = len(eski)
        sonuc["gelecek_mac"] = len(yeni)

        if eski and yeni:
            sonuc["durum"] = "KAYNAK_ERISIMI_VAR"

        elif eski:
            sonuc["durum"] = "SADECE_GECMIS_VAR"

        elif yeni:
            sonuc["durum"] = "SADECE_FIKSTUR_VAR"

        else:
            sonuc["durum"] = "VERI_BULUNAMADI"

    except Exception as exc:
        sonuc["durum"] = "KAYNAK_HATASI"
        sonuc["hata"] = str(exc)

    return sonuc


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--cikti",
        default="lig_kaynak_raporu.json"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=len(ADAYLAR)
    )
    parser.add_argument("--oncelikli", action="store_true")

    args = parser.parse_args()

    if not 1 <= args.limit <= len(ADAYLAR):
        parser.error("Gecersiz tarama limiti")

    now = datetime.now(timezone.utc)
    sonuclar = []

    secilen = list(ADAYLAR.items())
    if args.oncelikli:
        kodlar = ("fin.1", "rou.1", "sui.1", "pol.1", "irl.1", "sco.3", "sco.4")
        secilen = [(kod, ADAYLAR[kod]) for kod in kodlar]

    for kod, ad in secilen[:args.limit]:

        sonuc = lig_dogrula(kod, ad, now)
        sonuclar.append(sonuc)

        print(kod, sonuc["durum"])
        time.sleep(0.5)

    rapor = {
        "surum": "LIG KAYNAK DOGRULAMA V1",
        "tarih_utc": now.isoformat(),
        "aday_sayisi": len(ADAYLAR),
        "taranan": len(sonuclar),
        "erisim_var": sum(
            s["durum"] == "KAYNAK_ERISIMI_VAR"
            for s in sonuclar
        ),
        "otomatik_aktivasyon": False,
        "ana_motor_degisti": False,
        "ligler": sonuclar
    }

    with Path(args.cikti).open(
        "x", encoding="utf-8"
    ) as f:
        json.dump(
            rapor, f,
            ensure_ascii=False,
            indent=2
        )


if __name__ == "__main__":
    main()
