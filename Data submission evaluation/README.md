# Data submission evaluation

Checks the files teams upload to the SAPHFIRE 2026 sciebo folder against
[`SAPHFIRE_2026_Data_Submission_Format.pdf`](SAPHFIRE_2026_Data_Submission_Format.pdf)
(the version shared with all teams) and emails a report for every upload.

Accepted files are archived automatically: a harmonised CSV goes into the
experiment folder in `Archive - Download`, the untouched original is moved to
`Archive - Download/_Originals/`, so **Incoming only holds what is pending**.
Nothing is ever deleted; reports and watcher state stay local in `reports/` and
`state/` (git-ignored).

```
SAPHFIRE 2026/
  SAPHFIRE_2026_Submission_Status.html      instruments x experiments, refreshed automatically
  SAPHFIRE_2026_Submission_Status.pdf       same page as PDF (opens in the sciebo web viewer)
  Incoming - Upload/                        pending only (rejected / needs confirmation / not yet checked)
  Archive - Download/
    2026-06-30_E01_Smoldering-Fire_Night-to-Day/   harmonised CSVs of all its days + EXPERIMENT_INFO.txt
    ...                                            (E01..E12)
    Non-experiment days/2026-06-29_Integration/ ...
    Metadata/                                      current Metadata.*.txt per instrument
    _Originals/<same folders>/                     untouched originals
    _Originals/<folder>/_superseded/<name>.vN.ext  every earlier version
    archive_log.csv                                one row per version: time, verdict, SHA-256
```

**Archive format** (one format for everything): CSV in the submission layout,
`time_utc` first, `quantity [unit]` columns, provenance header lines (#) with
source file, SHA-256, version, experiment and time reference. Values and
timestamps are never changed (start, centre or end exactly as delivered, stated in
the header); only unit labels are made ASCII (`cm!U-3!N` -> `cm-3`, `°C` ->
`degC`, blank -> `1`). SAPHIR `@STDEV` becomes `<name>_STDEV`; `@NO_OF_POINTS`
and `@INTERVAL_T` are dropped. HDF5 size distributions get one column per bin.

**Versions:** a re-uploaded file that passes becomes version N+1: the harmonised
CSV is replaced (header shows the version), the previous original moves to
`_superseded/`, and `archive_log.csv` gets a new row. An identical re-upload
creates no new version.

## Files

| File | What it does |
|---|---|
| `rules.py` | Every rule from the PDF: tokens, units, filename pattern, metadata keys. Edit here to add a token. Also the per-instrument exceptions: accepted warnings (`ACKNOWLEDGED_WARNINGS`), team notes for the public page (`INSTRUMENT_NOTES`), period files (`PERIOD_FILES`), token aliases and integration-time changes (`INTEGRATION_TIME_HISTORY`). |
| `settings.py` | Paths on this PC (sciebo Incoming/Archive, Z: SAPHIR data), email recipient, polling interval. |
| `campaign.py` | Reads the experiment calendar and per-day instrument status from `SAPHFIRE 2026 - Experiments and Instrument Status.xlsx` (repo root). `python campaign.py` prints the matrix. |
| `import_saphir.py` | For every campaign day on `Z:\IEK8-SAPHIR\data\YYYY\MM\DD`: copies `SAPHIR.collected`, `SAPHIR.LIF.ROx`, `SAPHIR.LP_LIF.kOH` and the trace-gas files unmodified into Incoming, merges the 40 photolysis-frequency files into one `YYYY-MM-DD.JVALUES.FZJ.csv`, re-copies/rebuilds whatever changed on Z:, and reports products it does not know yet. `--inventory` prints what exists per day. |
| `jvalues.py` | The J-value merge (chamber `_SAPHIR` and outside `_AMBIENT` columns, values unchanged, metadata file generated). |
| `validator.py` | Checks one file (CSV, HDF5, SAPHIR NetCDF, metadata) and returns PASS/INFO/WARN/FAIL per rule. |
| `report.py` | Turns results into one HTML page (email body + attachment). |
| `feedback.py` | Ready-to-forward fix list per team (must fix / please confirm, what to do, all affected columns). |
| `evaluate.py` | Manual run: evaluate Incoming (or given files) and write a report. |
| `watcher.py` | Watches Incoming, evaluates new uploads, emails the report via Outlook. |
| `archive.py` | Archives ACCEPTED files (and ones approved with `--approve`), keeps versions, writes EXPERIMENT_INFO.txt. |
| `harmonise.py` | Converts CSV / HDF5 / SAPHIR NetCDF into the archive CSV layout. |
| `overview.py` | Writes the status page into the SAPHFIRE 2026 folder. |
| `pages.py` | Publishes the public copy of the status page to GitHub Pages. |
| `notify.py` | Sends the email through the local Outlook profile. |
| `tests/` | Synthetic good and broken files, one per rule. |

## Verdicts

- **ACCEPTED**: the tool can process the file as is.
- **NEEDS CONFIRMATION** (WARN items): processable, but something needs the
  team's confirmation, e.g. exact zeros, institution vs PI mismatch, odd-H formulas.
- **REJECTED** (any FAIL): the team must fix the file and upload it again.

Policy decisions beyond the PDF (2026-10-03):
- Mass spectrometry columns named by ion mass (`mz69.069 [ppbv]`) are rejected:
  quantified data without a formula assignment are of no use.
- Exact zeros are a warning to clarify with the team, not a rejection. Once a team
  has explained a warning, it can be accepted per instrument in
  `rules.ACKNOWLEDGED_WARNINGS`; it then shows as INFO and no longer blocks
  archiving. Zeros are always accepted for SMPS-AMS, SMPS-WALLE, CPC-WALLE, AETHALOMETER
  and AMS (zero counts / no absorption are real; AMS zeros come from the software and
  the time series goes negative anyway). PTRMS zeros are checked again: after the
  latest processing updates the PTR data should contain no exact zeros.
- REJECTED files are deleted from Incoming after the report email has gone out, so
  the team can upload the corrected file under the same name (sciebo upload links
  cannot overwrite). The status page keeps showing "Needs fixing" until then.
  NEEDS CONFIRMATION files stay in Incoming until approved.
- Reports go to G. Gkatzelis only during the test-file phase, not to the teams.
- The token list is open: an unregistered instrument or institution token is a
  warning; tokens are added to `rules.py` as submissions arrive. The CHARON
  token is `H3OCHARON` (the PDF's `NH4CHARON` is a typo, still accepted).
- Native SAPHIR files keep their names. Blank units, `%`, `C` and zeros in them
  are accepted as is; `name@STDEV` / `@NO_OF_POINTS` companions are not checked.
- (2026-12-17) Meteorology (`ASS_METEO`, the weather tower) is no longer part of the
  archive or the status page: it is measured at another site and is only a last resort;
  temperature, pressure and humidity in the chamber are in `SAPHIR.collected.all_param`.
  The 17 archived files were withdrawn with `archive.withdraw()` (moved to the local
  `state/withdrawn/`, log rows `WITHDRAWN`), and the product is ignored on Z:.
- (2026-10-14) HDF5 2-D arrays stored as (bins, time) instead of (time, bins) are
  accepted (INFO) when the orientation is unambiguous and transposed in the archive
  copy. CSV rows of only commas (Excel's empty trailing rows) are skipped (INFO).

**Instrument notes** (data gaps, failures, raw vs corrected) reported by the teams
go into `rules.INSTRUMENT_NOTES`, in English, because they appear on the public page.
They override the workbook for the days they cover: "not running" days are not
expected (the cell shows "Not running" instead of "Missing"), and "issue" days mark
the cell with ⚠ and are listed under *Instrument notes from the teams*.

**AMS (2026-10-26):** the AMS time-series file (`AMS`, old PDF token `AMSTD` still
accepted with a warning) holds chamber (bypass) data only. Thermodenuder results go
into a separate CSV per day, `YYYY-MM-DD.AMS-THERMOGRAM.PATRAS.csv`, one row per TD
temperature per averaging period:
`period_start_utc, period_end_utc, TD_temperature [degC], MFR_Org [1], MFR_Org_STDEV [1], ...`.
Period-averaged mass spectra go into a third CSV, `YYYY-MM-DD.AMS-SPECTRA.PATRAS.csv`,
one row per m/z per period: `period_start_utc, period_end_utc, mz [1], OA_fraction [1]`.
Both are *period files* (`rules.PERIOD_FILES`: any `<instrument>-THERMOGRAM` or
`<instrument>-SPECTRA` token). Checks: the layout, period end after start, no repeated
period + axis value, fractions remaining within 0 to 1.5 (thermograms) or each spectrum
adding up to 0.9 to 1.1 (spectra); zero fractions are accepted. They use the
instrument's own metadata file (`Metadata.AMS.PATRAS.txt`).

AMS timestamps mark the end of each run (`time_reference = end`). The integration time
was 180 s until 2026-07-01 09:14 UTC and 60 s (+4 s saving) afterwards; the metadata
says 60, and `rules.INTEGRATION_TIME_HISTORY` lets the earlier files step at 180 s
without a warning. A period with the same start and end time is rejected: a single
run is given as its own start and end (start = end - integration time).

## Public status page

Besides the copy in sciebo, the watcher publishes the status page to
**https://ggkatzelis.github.io/2026-SAPHFIRE/** every time it rewrites it
(`pages.py`: commits `index.html` to the `gh-pages` branch through a separate clone
in `state/pages`, so the code working copy is never touched). This copy is public:
it leaves out the sciebo link and the free-text logbook notes, carries a `noindex`
tag, and is refused if it contains any value from `settings_local.py`. A failed push
is logged and retried with the next refresh. `SAPHFIRE_2026_Submission_Status.html`
in sciebo only forwards to this online page (so it is never out of date); the PDF
snapshot is the offline copy and still carries the sciebo link and the logbook notes. `python pages.py` publishes by hand;
`PAGES_PUBLISH = False` in `settings.py` switches it off.

Campaign facts the code relies on: the experiment logbook in the workbook is in
**UTC** (roof times match the SAPHIR `roof_all` signal to the minute); the
instrument status notes that say "LT" are local time (CEST = UTC+2).

## Use

```
evaluate_incoming.bat                       # check everything in Incoming now, open report
python evaluate.py path\to\file.csv         # check specific files
python evaluate.py --email                  # (re)send the report for everything pending
python import_saphir.py --dry-run           # SAPHIR files from Z: that would be copied
python import_saphir.py                     # copy new/re-processed SAPHIR files to Incoming
python campaign.py                          # experiments x instrument status matrix
python archive.py --dry-run                 # what would be archived
python archive.py                           # archive everything ACCEPTED, refresh status page
python archive.py --approve <file>          # archive a NEEDS CONFIRMATION file after checking it
python watcher.py --test-email              # check that Outlook can send
python watcher.py --once                    # email a report for anything new, then exit
python watcher.py --baseline                # mark current files as seen (no email)
run_watcher.bat                             # run continuously (what Task Scheduler starts)
```

The watcher pulls new or updated SAPHIR files from Z: every hour (`--no-import` to
skip). While Z: is unreachable (VPN not connected) it re-tries every 5 min, so the
import starts by itself once the VPN is up; after 2 h offline it emails one reminder.
Products that appear on Z: but are neither imported nor ignored in `settings.py`
(e.g. a newly processed NOx or TOC file) are emailed once each. It also scans Incoming every 60 s and waits until a file has been unchanged for 90 s
before evaluating it. Files that arrive together go out as one email. A file
that is replaced (size or time changes) is evaluated again. Log:
`state/watcher.log`.

**Every email** is a report that can be forwarded as is (no salutation or signature): per team, what must be
fixed (blocking) and what needs confirming, with what to do and the full list of
affected columns. The same text is saved as `reports/<time>_<TEAM>_feedback.txt`
and attached, followed by the technical report.

**Runs at log-in** as the Windows scheduled task "SAPHFIRE upload watcher"
(`pythonw.exe watcher.py`, no window; registered 2026-10-03). Manage it in the
*Task Scheduler* app, or from PowerShell:
```
Get-ScheduledTask   -TaskName "SAPHFIRE upload watcher"     # state
Start-ScheduledTask -TaskName "SAPHFIRE upload watcher"     # start now
Stop-ScheduledTask  -TaskName "SAPHFIRE upload watcher"     # stop
Unregister-ScheduledTask -TaskName "SAPHFIRE upload watcher"  # remove
```
Stop the task before editing a module it imports, and start it again afterwards.
If reports stop, look for `Scan failed` in `state/watcher.log`: a scan fails (and
is retried every minute) while Outlook cannot create an email, e.g. right after
log-in before Outlook has started; it recovers by itself.
To set it up on another PC (PowerShell, no admin needed):
```
$dir = "<repo>\Data submission evaluation"; $py = "<venv>\Scripts\pythonw.exe"
Register-ScheduledTask -TaskName "SAPHFIRE upload watcher" `
  -Action (New-ScheduledTaskAction -Execute $py -Argument "`"$dir\watcher.py`"" -WorkingDirectory $dir) `
  -Trigger (New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME") `
  -Settings (New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew)
```

Tests: `...\.venv\Scripts\python.exe -m pytest "Data submission evaluation\tests" -q`

## Setup on a new machine

The repository is public, so three things are **not** in git:

- `settings_local.py`: the sciebo folder path, the share link and the email
  recipient. Copy `settings_local.example.py` to `settings_local.py` and fill it in.
- `SAPHFIRE_2026_Data_Submission_Format.pdf`: the rules, which contain the upload
  link and access code. Copy it from the sciebo folder.
- `../SAPHFIRE 2026 - Experiments and Instrument Status.xlsx`: the experiment
  calendar and instrument status read by `campaign.py`. Place it in the repo root.

The watcher also needs git on PATH (Git for Windows; GitHub Desktop's bundled git
is not on PATH) for the public page, Outlook for the emails and the Z: drive for
the SAPHIR import. `settings_local.py` may list several sciebo locations; the first
that exists is used, so one file works on more than one PC. Several PCs can publish
the status page (each refresh starts from the online `gh-pages` branch), but run
the watcher on **one PC only**: two watchers would both email, archive and import.
