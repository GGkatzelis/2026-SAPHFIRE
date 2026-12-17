"""Local paths and watcher/notification settings (machine specific, not rules).

The rules themselves live in ``rules.py``; this file only says *where* things
are on this PC and *who* gets the upload emails.
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent

# Private values (sciebo folder, share link, email) live in settings_local.py,
# which is git-ignored because this repository is public. Copy
# settings_local.example.py to settings_local.py and fill it in.
try:
    from settings_local import NOTIFY_TO, SCIEBO_ROOT, SCIEBO_SHARE_URL
except ImportError:                                  # fresh clone: harmless placeholders
    SCIEBO_ROOT = HERE / "_sciebo_not_configured" / "SAPHFIRE 2026"
    SCIEBO_SHARE_URL = ""
    NOTIFY_TO = ""
SCIEBO_ROOT = Path(SCIEBO_ROOT)
INCOMING = SCIEBO_ROOT / "Incoming - Upload"
ARCHIVE = SCIEBO_ROOT / "Archive - Download"
ARCHIVE_METADATA = ARCHIVE / "Metadata"            # current metadata file per instrument
ARCHIVE_ORIGINALS = ARCHIVE / "_Originals"         # untouched originals, moved out of Incoming
ARCHIVE_LOG = ARCHIVE / "archive_log.csv"          # one row per archived file version
STATUS_HTML = SCIEBO_ROOT / "SAPHFIRE_2026_Submission_Status.html"
# PDF snapshot of the same page: sciebo's web viewer shows PDFs in the browser
# (HTML is only downloaded), so this is the version that works from a share link.
STATUS_PDF = SCIEBO_ROOT / "SAPHFIRE_2026_Submission_Status.pdf"
# Public copy of the status page on GitHub Pages (branch gh-pages of this repository),
# pushed from a separate clone in state/pages whenever the page is rewritten. That copy
# leaves out the sciebo link and the logbook notes.
PAGES_PUBLISH = True
PAGES_REMOTE = "https://github.com/GGkatzelis/2026-SAPHFIRE.git"
PAGES_BRANCH = "gh-pages"
PAGES_URL = "https://ggkatzelis.github.io/2026-SAPHFIRE/"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

# Which verdicts are archived automatically. NEEDS CONFIRMATION files stay in
# Incoming (pending) until approved with:  python archive.py --approve <file>
AUTO_ARCHIVE = True
AUTO_ARCHIVE_VERDICTS = ("ACCEPTED",)
# REJECTED files are deleted from Incoming once the report email has been sent, so
# the team can upload the corrected file under the same name (the sciebo upload link
# cannot overwrite). Only a one-line note is kept, for the status page.
DELETE_REJECTED = True

# SAPHIR data system on the Z: drive: <SAPHIR_Z>\YYYY\MM\DD\YYYY-MM-DD.<product>.nc
SAPHIR_Z = Path(r"Z:\IEK8-SAPHIR\data")
# Copied into Incoming unmodified, with native names, whenever new or updated on Z:.
SAPHIR_IMPORT_PRODUCTS = (
    "SAPHIR.collected.all_param",   # chamber state: flows, dilution, roof, T, p, RH
    "SAPHIR.LIF.ROx",               # LIF: OH, HO2, RO2, ROx
    "SAPHIR.LP_LIF.kOH",            # OH reactivity
    # trace gases (first seen on Z: Nov 2026)
    "SAPHIR.2BTECH_211_1014.O3.60s",                      # O3, 2B Technologies
    "SAPHIR.ECOPYHSICS_CLD780TR_78515.NO_NO2_NOX.60s",    # NO, NO2, NOx, chemiluminescence (sic: ECOPYHSICS)
    "SAPHIR.AIRYX_ICAD_1008.NO_NO2_NOX_CHOCHO.60s",       # NO, NO2, NOx, glyoxal, Airyx ICAD
    "SAPHIR.AIRYX_ICAD_1062.NO2_HONO.60s",                # NO2, HONO, Airyx ICAD
    "SAPHIR.MIRO_MGA10_0017.CH4_NH3_H2O_CO_NO_CO2_N2O_NO2_HONO_O3_OCS.60s",  # MIRO MGA10 laser
    "SAPHIR.PICARRO_G2307_LBDS2107.HCHO_CH4_H2O.60s",     # HCHO, Picarro G2307
    "SAPHIR.PICARRO_G2301_CFADS2561.CO2_CH4_H2O.60s",     # CO2, CH4, Picarro G2301
)
# Photolysis frequencies: one file per j and location on Z: (SAPHIR.SR.jNO2, AMBIENT.SR.jO1D,
# ...). They are merged into ONE submission-format CSV per day instead of copied.
JVALUE_PREFIXES = ("SAPHIR.SR.j", "AMBIENT.SR.j")
JVALUES_TOKEN = ("JVALUES", "FZJ")
# Products on Z: deliberately not imported (chamber engineering, PLUS reactor, raw sps).
# Anything neither imported nor listed here is reported as "new on Z:".
# ASS_METEO (weather tower) was dropped on 17 Dec 2026: it is measured at another site and
# only a last resort; chamber T, p and RH are in SAPHIR.collected.all_param.
SAPHIR_IGNORED_PRODUCTS = ("ASS_METEO.all_param", "SAPHIR.air.all_param", "SAPHIR.usa.all_param",
                           "SAPHIR.sps.all_param.10sec", "SAPHIR.sps.all_param.60sec",
                           "PLUS.sps.all_param.10sec")
SAPHIR_IMPORT_EVERY_MIN = 60    # the watcher re-checks Z: this often
SAPHIR_RETRY_MIN = 5            # ...and this often while Z: is unreachable (VPN not up)
Z_OFFLINE_EMAIL_HOURS = 2       # email a reminder once Z: has been unreachable this long

# Local outputs (git-ignored). Nothing here is ever written to sciebo.
REPORT_DIR = HERE / "reports"
STATE_DIR = HERE / "state"

# Signature under the team fix lists (feedback.py); can be overridden in settings_local.py
try:
    from settings_local import FEEDBACK_SIGNATURE
except ImportError:
    FEEDBACK_SIGNATURE = "The SAPHFIRE 2026 data team"

# Upload watcher (the email recipient NOTIFY_TO is set in settings_local.py)
POLL_SECONDS = 60          # how often Incoming is scanned
STABLE_SECONDS = 90        # a file must be unchanged this long (sync finished)

# Sciebo / OS temporary and sync-bookkeeping files that are never submissions.
IGNORE_PREFIXES = (".", "~", "._")
IGNORE_SUFFIXES = (".part", ".tmp", ".crdownload", ".db", ".lnk", ".ini")
