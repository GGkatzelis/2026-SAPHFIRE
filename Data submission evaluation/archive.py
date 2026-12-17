"""Move accepted submissions out of Incoming into the archive, with versioning.

For every file in Incoming - Upload that is ACCEPTED (or that you approve by
hand), this
  1. writes the harmonised CSV into its experiment folder of Archive - Download
     (metadata files go to Archive - Download/Metadata),
  2. moves the untouched original to Archive - Download/_Originals/<same folder>,
     so Incoming only ever holds what is still pending,
  3. keeps the previous version when a file is uploaded again: the old original
     goes to _Originals/<folder>/_superseded/<name>.v<N>.<ext>, the harmonised
     copy is replaced and its header shows the new version,
  4. appends one row per version to Archive - Download/archive_log.csv
     (time, file, version, verdict, SHA-256), the version history,
  5. refreshes EXPERIMENT_INFO.txt in every experiment folder and the status
     page SAPHFIRE_2026_Submission_Status.html in the SAPHFIRE 2026 folder.

REJECTED and NEEDS CONFIRMATION files stay in Incoming (= pending).

    python archive.py --dry-run              # what would be archived
    python archive.py                        # archive everything ACCEPTED
    python archive.py --approve 2026-06-30.PTRMS.FZJ.csv   # archive a NEEDS CONFIRMATION file
    python archive.py --status-only          # just rebuild the status page
    python archive.py --rebuild              # regenerate all harmonised CSVs from the originals
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import campaign
import rules as R
import settings as S
from evaluate import submission_files
from harmonise import harmonised_text
from validator import FileReport, evaluate_file

LOG_FIELDS = ["archived_utc", "file", "folder", "version", "verdict", "how", "sha256",
              "size_bytes", "harmonised", "superseded_as"]


# --- locations -------------------------------------------------------------------
def folder_for(name: str) -> str:
    """Archive folder (relative) for a file, from the date in its name."""
    if name.startswith("Metadata."):
        return "Metadata"
    day, _ = R.file_key(name)
    exp = campaign.experiment_for(day) if day else None
    if exp:
        return exp.folder
    return f"{EXTRA_DAYS}/{day}" if day else f"{EXTRA_DAYS}/undated"


# Days outside the experiment calendar (e.g. TOC after the campaign): kept as a backup,
# never added to the SAPHFIRE experiment list or the status page.
EXTRA_DAYS = "_Extra days (not SAPHFIRE)"
EXTRA_README = """Days outside the SAPHFIRE 2026 experiment calendar

These files were uploaded for days that are not SAPHFIRE experiments or campaign days
(for example TOC data from the end of July). They are kept here only as a backup.
They are not part of the SAPHFIRE data set and do not appear on the status page.
"""


def original_path(name: str) -> Path:
    return S.ARCHIVE_ORIGINALS / folder_for(name) / name


def harmonised_path(name: str) -> Path:
    if name.startswith("Metadata."):
        return S.ARCHIVE_METADATA / name
    return S.ARCHIVE / folder_for(name) / (Path(name).stem + ".csv")


# --- version log -----------------------------------------------------------------
def read_log() -> list[dict]:
    try:
        with open(S.ARCHIVE_LOG, newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))
    except FileNotFoundError:
        return []


def latest_versions() -> dict[str, dict]:
    """file name -> its most recent log row; files withdrawn from the archive are left out."""
    out = {}
    for row in read_log():
        out[row["file"]] = row
    return {f: r for f, r in out.items() if r["verdict"] != "WITHDRAWN"}


def _append_log(row: dict) -> None:
    new = not S.ARCHIVE_LOG.exists()
    with open(S.ARCHIVE_LOG, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"~{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


# --- archiving -------------------------------------------------------------------
def _provenance(name, digest, version, archived_utc, verdict, how, rep) -> list[str]:
    exp = campaign.experiment_for(rep.date) if rep.date else None
    lines = [
        f"source_file = {name}",
        f"source_sha256 = {digest}",
        f"version = {version} (archived {archived_utc} UTC; history in archive_log.csv)",
        f"verdict = {verdict}" + (" (approved by hand)" if how == "approved" else ""),
    ]
    if exp:
        lines.append(f"experiment = {exp.label if exp.is_experiment else 'non-experiment day'}"
                     f": {exp.title} ({', '.join(map(str, exp.days))})")
    tref = rep.summary.get("time_reference")
    if tref:
        lines.append(f"time_reference = {tref} of the averaging interval")
    return lines


def rebuild_harmonised(log=print) -> int:
    """Regenerate every harmonised CSV from its archived original (same version, no new
    log row), e.g. after a change in the CSV writer. Values are re-read, never edited."""
    n = 0
    for name, row in latest_versions().items():
        orig = original_path(name)
        if name.startswith("Metadata.") or not orig.exists():
            continue
        rep = evaluate_file(orig, None, [S.ARCHIVE_METADATA])
        prov = _provenance(name, row["sha256"], row["version"], row["archived_utc"],
                           row["verdict"], row["how"], rep)
        _write_atomic(harmonised_path(name), harmonised_text(orig, prov))
        n += 1
    log(f"  rebuilt {n} harmonised file(s)")
    return n


def withdraw(match: str, dry_run: bool = False, log=print) -> int:
    """Take every archived file whose name contains ``match`` out of the archive: the
    harmonised CSV and the original (with its superseded versions) move to the local
    state/withdrawn/ folder, nothing is deleted, and the log gets a WITHDRAWN row."""
    dest = S.STATE_DIR / "withdrawn"
    n = 0
    for name, row in latest_versions().items():
        if match not in name or name.startswith("Metadata."):
            continue
        orig, harm = original_path(name), harmonised_path(name)
        old = sorted((orig.parent / "_superseded").glob(Path(name).stem + ".v*")) \
            if (orig.parent / "_superseded").is_dir() else []
        log(f"  {'would withdraw' if dry_run else 'withdrew'}  {name}")
        n += 1
        if dry_run:
            continue
        for p in [harm, orig, *old]:
            if p.exists():
                target = dest / p.relative_to(S.ARCHIVE)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), str(target))
        _append_log({**row, "archived_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                     "verdict": "WITHDRAWN", "how": "manual", "harmonised": "", "superseded_as": ""})
    return n


def archive_file(src: Path, rep: FileReport, how: str = "auto", log=print) -> dict:
    name = src.name
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    digest = sha256(src)
    prev = latest_versions().get(name)
    orig, harm = original_path(name), harmonised_path(name)

    if prev and prev["sha256"] == digest and orig.exists():
        os.replace(src, orig)                 # identical re-upload: no new version
        log(f"  same as v{prev['version']}  {name} (identical re-upload, removed from Incoming)")
        return prev

    version = int(prev["version"]) + 1 if prev else 1
    provenance = _provenance(name, digest, version, now, rep.verdict, how, rep)

    if name.startswith("Metadata."):
        text = src.read_bytes().decode("utf-8-sig", errors="replace").replace("\r\n", "\n")
    else:
        text = harmonised_text(src, provenance)
    _write_atomic(harm, text)

    superseded = ""
    orig.parent.mkdir(parents=True, exist_ok=True)
    if orig.exists():
        old = orig.parent / "_superseded" / f"{orig.stem}.v{version - 1}{orig.suffix}"
        old.parent.mkdir(parents=True, exist_ok=True)
        os.replace(orig, old)
        superseded = str(old.relative_to(S.ARCHIVE))
    shutil.move(str(src), str(orig))

    row = {"archived_utc": now, "file": name, "folder": folder_for(name), "version": version,
           "verdict": rep.verdict, "how": how, "sha256": digest,
           "size_bytes": orig.stat().st_size, "harmonised": str(harm.relative_to(S.ARCHIVE)),
           "superseded_as": superseded}
    _append_log(row)
    log(f"  archived v{version}  {name} -> {row['harmonised']}")
    return row


def write_experiment_info() -> None:
    """EXPERIMENT_INFO.txt in every experiment / non-experiment folder."""
    status = campaign.instrument_status()
    for e in campaign.experiments():
        lines = [f"SAPHFIRE 2026 - {e.label if e.is_experiment else 'Non-experiment day'}: {e.title}",
                 f"Days (UTC): {', '.join(map(str, e.days))}", "",
                 "Logbook (times in UTC; from 'SAPHFIRE 2026 - Experiments and Instrument Status.xlsx')"]
        for d in e.days:
            lines += ["", f"[{d}]"] + [f"  {l}" for l in (e.logbook.get(d) or "(no entry)").splitlines()
                                       if l.strip()]
        lines += ["", "Instrument status during this experiment (from the same workbook; 'LT' = CEST)"]
        for inst, days in status.items():
            parts = []
            for d in e.days:
                st, note = days.get(d, ("unknown", ""))
                parts.append(f"{d:%m-%d} {st}" + (f" - {' '.join(note.split())}" if note else ""))
            lines.append(f"  {inst:22s} " + " | ".join(parts))
        path = S.ARCHIVE / e.folder / "EXPERIMENT_INFO.txt"
        text = "\n".join(lines) + "\n"
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            _write_atomic(path, text)
    extra = S.ARCHIVE / EXTRA_DAYS
    if extra.is_dir() and not (extra / "README.txt").exists():
        _write_atomic(extra / "README.txt", EXTRA_README)


REJECTED_NOTES = S.STATE_DIR / "rejected.json"


def read_rejected() -> dict[str, dict]:
    """file name -> {"time", "fails"} for rejected files that were deleted from Incoming."""
    try:
        return json.loads(REJECTED_NOTES.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def delete_rejected(reports: list[FileReport], log=print) -> list[str]:
    """Delete REJECTED files from Incoming (call only after the report email went out),
    so the corrected file can be uploaded under the same name. Keeps a one-line note per
    file for the status page; the report itself is in reports/ and in the email."""
    notes, gone = read_rejected(), []
    for r in reports:
        if r.verdict != "REJECTED" or not r.path.exists():
            continue
        try:
            r.path.relative_to(S.INCOMING)
        except ValueError:
            continue                              # never delete outside Incoming
        r.path.unlink()
        notes[r.path.name] = {"time": dt.datetime.now(dt.timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S"), "fails": r.count("FAIL")}
        gone.append(r.path.name)
        log(f"  deleted (rejected)  {r.path.name}")
    if gone:
        S.STATE_DIR.mkdir(parents=True, exist_ok=True)
        REJECTED_NOTES.write_text(json.dumps(notes, indent=1), encoding="utf-8")
    return gone


def evaluate_incoming() -> list[FileReport]:
    return [evaluate_file(p, S.INCOMING, [S.ARCHIVE_METADATA]) for p in submission_files(S.INCOMING)]


def run_archive(reports: list[FileReport] | None = None, approve=(), dry_run: bool = False,
                log=print, force: bool = False) -> list[dict]:
    """Archive what qualifies among ``reports`` (default: evaluate all of Incoming).
    ``force`` lets ``approve`` archive a REJECTED file too, after checking it by hand
    (a one-off exception, e.g. a real value that happens to equal a fill value)."""
    if reports is None:
        reports = evaluate_incoming()
    approve = set(approve)
    done = []
    # metadata first, so data files of the same batch find it in the archive
    for rep in sorted(reports, key=lambda r: not r.path.name.startswith("Metadata.")):
        name = rep.path.name
        if not rep.path.exists() or rep.path.parent != S.INCOMING:
            continue                                 # gone, or inside a subfolder
        if rep.verdict in S.AUTO_ARCHIVE_VERDICTS:
            how = "auto"
        elif name in approve and (rep.verdict != "REJECTED" or force):
            how = "approved"
        else:
            if name in approve:
                log(f"  cannot approve {name}: it is REJECTED (fix the FAIL items first, "
                    "or --force after checking it)")
            continue
        if dry_run:
            log(f"  would archive  {name} -> {harmonised_path(name).relative_to(S.ARCHIVE)}")
            done.append({"file": name})
            continue
        done.append(archive_file(rep.path, rep, how, log))
    if not dry_run:
        write_experiment_info()
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--approve", nargs="+", default=[], metavar="FILE",
                    help="also archive these NEEDS CONFIRMATION files")
    ap.add_argument("--force", action="store_true",
                    help="with --approve: archive even a REJECTED file (checked by hand)")
    ap.add_argument("--status-only", action="store_true", help="only rebuild the status page")
    ap.add_argument("--rebuild", action="store_true",
                    help="regenerate all harmonised CSVs from the archived originals")
    args = ap.parse_args(argv)

    import overview
    if args.rebuild:
        rebuild_harmonised()
    elif not args.status_only:
        reports = evaluate_incoming()
        done = run_archive(reports, args.approve, args.dry_run, force=args.force)
        pending = [r for r in reports if r.path.exists() and r.path.parent == S.INCOMING]
        print(f"\n{'would archive' if args.dry_run else 'archived'} {len(done)}, "
              f"pending in Incoming {len(pending) - (len(done) if args.dry_run else 0)}")
    if not args.dry_run:
        out = overview.write_status_page()
        print(f"Status page: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
