"""OLYMPUS LAB - Independent configuration."""

from pathlib import Path
from zoneinfo import ZoneInfo

VERSION = "OLYMPUS-1.0"
ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent

DATA_BANK = (
    PROJECT_ROOT
    / "dunya_veri_merkezi"
    / "veri_bankasi.json"
)

ARCHIVE_DIR = ROOT / "archive"
STATE_DIR = ROOT / "state"
REPORT_DIR = ROOT / "reports"

TIMEZONE = ZoneInfo("Europe/London")

ENGINES = (
    "ZEUS X",
    "ATHENA X",
    "APOLLO X",
    "ODIN X",
    "HADES X",
    "CHAOS X",
)

GOAL_LINES = (1.5, 2.5, 3.5, 4.5, 5.5, 6.5)

TOP_LINES = (2.5, 3.5, 4.5, 5.5, 6.5)

TOP_LISTS = {
    "TOP5": (5, 1),
    "TOP10": (10, 1),
    "TOP20": (20, 7),
    "TOP20_MIX": (20, 7),
    "BANKO2": (2, 1),
}

SCORE_SECTIONS = (
    "GUNLUK_SKOR",
    "SKOR_DOGRU_YANLIS",
    "SKOR_PERFORMANS_ARSIVI",
)

ACADEMY_SECTIONS = (
    "MITOLOJI_LIGI",
    "MITOLOJI_SKOR_LIGI",
    "OLYMPUS_ARENASI",
    "MATEMATIK_DNA",
    "HATA_LABORATUVARI",
    "SAMPIYON_VE_MEYDAN_OKUYAN",
    "SISTEM_SAGLIK_MERKEZI",
    "KALIBRASYON_MERKEZI",
    "TUTARLILIK_LIGI",
    "SAMPIYONLAR_ARSIVI",
)

FIXED_PROBABILITY_THRESHOLD = None
LOCK_BEFORE_KICKOFF = True
PRESERVE_ARCHIVES = True
READ_ONLY_DATA_BANK = True
ALLOW_LEGACY_MODIFICATION = False
AUTOMATIC_ACTION = False
REQUIRE_HEALTH_CHECK = True
REQUIRE_VALIDATION = True

PRODUCTION_ENABLED = False
