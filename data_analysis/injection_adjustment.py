"""What went into the chamber, judged by the measurements: OH reactivity, TOC, PTR and trace gases.

For every injection into the dark chamber the logged amount gives an expected step in

    OH reactivity   sum of ppbv x k_OH(298 K)            against LP-LIF kOH
    organic carbon  sum of ppbv x carbon atoms            against TOC (CO is not in the TOC signal)

The step is the plateau before the next injection minus the plateau before this one. The
ratio measured / expected is the factor that brings the logged amount to the measurement.
Injections closer together than ``MERGE_MIN`` are treated as one step.

For CO, NO and NO2 from the gas bottles and for the HONO bubbler the step is taken from the
trace-gas instruments themselves (MIRO CO, CLD NO and NO2, ICAD HONO).

    python injection_adjustment.py      # tables in the terminal, CSVs in output/

Reads the archived files through ``ptr_vs_injections.archive_dir()``. Figures:
``injection_adjustment_figures.py``.
"""
from __future__ import annotations

import re
from functools import lru_cache

import numpy as np
import pandas as pd

from injections import OUTPUT_DIR, injection_log, load_events
from ptr_vs_injections import WINDOWS, archive_dir

M_PER_PPB = 1013.25e2 / (1.380649e-23 * 298.15) * 1e-6 * 1e-9      # molecules cm-3 per ppbv (298.15 K, 1013.25 hPa)
K_INORG = {"CO": 2.3e-13, "NO": 9.8e-12, "NO2": 1.06e-11, "HONO": 6.0e-12}   # cm3 s-1, 298 K, 1 atm
MERGE_MIN = 8.0             # injections closer than this are one step
SETTLE = {"koh": 3.0, "toc": 5.0}       # minutes after an injection before the signal is used
PLATEAU = {"koh": 6.0, "toc": 11.0}     # minutes averaged before the next injection
MIN_EXPECTED = {"koh": 2.5, "toc": 15.0}   # smaller expected steps are inside the scatter (s-1, ppbC)
NOISE = {"koh": 0.03, "toc": 0.03}      # least scatter of a plateau, as a fraction of its level
CLEAR = 3.0                 # a step is used when the expected step is at least this many times its uncertainty
DARK_RULES = ("10 min before roof opening", "Night", "Roof stayed closed")

FILES = {"koh": "SAPHIR.LP_LIF.kOH", "toc": "TOC.FZJ",
         "cld": "SAPHIR.ECOPYHSICS_CLD780TR_78515.NO_NO2_NOX.60s",
         "icad": "SAPHIR.AIRYX_ICAD_1062.NO2_HONO.60s",
         "miro": "SAPHIR.MIRO_MGA10_0017.CH4_NH3_H2O_CO_NO_CO2_N2O_NO2_HONO_O3_OCS.60s",
         "o3": "SAPHIR.2BTECH_211_1014.O3.60s", "chamber": "SAPHIR.collected.all_param"}


def carbons(formula: str) -> int:
    m = re.search(r"C(\d*)(?![a-z])", formula)
    return (int(m.group(1)) if m.group(1) else 1) if m else 0


@lru_cache(maxsize=None)
def load(day: str, kind: str) -> pd.DataFrame | None:
    """One archived file of a day; columns without the unit. None if it is not in the archive."""
    hits = list(archive_dir().glob(f"*/{day}.{FILES[kind]}.csv"))
    if not hits:
        return None
    d = pd.read_csv(hits[0], comment="#", parse_dates=["time_utc"]).set_index("time_utc").sort_index()
    d.columns = [c.split(" [")[0] for c in d.columns]
    return d.apply(pd.to_numeric, errors="coerce")


def series(day: str, name: str) -> pd.Series | None:
    """A measured series by short name: kOH, TOC, NO, NO2, HONO, CO, O3, roof."""
    kind, col = {"kOH": ("koh", "kOH"), "TOC": ("toc", "carbon_gas_av"), "NO": ("cld", "NO"), "NO2": ("cld", "NO2"),
                 "HONO": ("icad", "HONO"), "CO": ("miro", "CO"), "O3": ("o3", "O3"), "roof": ("chamber", "roof_all")}[name]
    d = load(day, kind)
    if d is None or col not in d:
        return None
    s = d[col]
    if name == "TOC":                      # the two TOC columns alternate; together they are the full series
        s = s.fillna(d["carbon_gas"])
    return s.dropna()


def ozone(day: str) -> pd.Series | None:
    """O3 from the 2B monitor, or from the MIRO where the 2B file is not archived."""
    s = series(day, "O3")
    if s is None:
        m = load(day, "miro")
        s = None if m is None else m["O3"].dropna()
    return s


def _mean(s: pd.Series, t0, t1) -> tuple[float, int]:
    w = s[(s.index >= t0) & (s.index < t1)]
    return (float(w.mean()), len(w)) if len(w) else (np.nan, 0)


def _sd(s: pd.Series, t0, t1) -> float:
    w = s[(s.index >= t0) & (s.index < t1)]
    return float(w.std()) if len(w) > 1 else 0.0


def _k_oh() -> dict[str, float]:
    from injection_model import load_planner
    c = load_planner().compounds
    k = dict(zip(c["compound"], c["k_oh_298"]))
    k.update({"CO": K_INORG["CO"], "NO": K_INORG["NO"], "NO2": K_INORG["NO2"],
              "d-Limonene": 1.65e-10, "b-Pinene": 7.6e-11, "2-nonanone": 1.22e-11, "2-decanone": 1.32e-11})   # as in rate_constants.csv
    return k


def _label(route: str, compounds) -> str:
    if route.startswith("Solution"):
        return "Mix " + route.split()[-1]
    return ", ".join(dict.fromkeys(compounds))


def dark_injections(log: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per compound injected into the dark chamber, with its expected kOH and carbon.

    ``step`` numbers the injections of a window; ``anchor`` is where the dark period ends."""
    log = injection_log() if log is None else log
    k = _k_oh()
    rows = []
    for w in WINDOWS:
        if not w.rule.startswith(DARK_RULES):
            continue
        d = log[(log.date == w.date) & (log.expected_ppbv > 0) & (log.time_utc >= w.inj_from) & (log.time_utc < w.inj_to)]
        for (t, route), g in d.groupby(["time_utc", "route"], sort=True):
            for r in g.itertuples():
                rows.append({"experiment": w.experiment, "date": w.date, "time_utc": t, "anchor": w.anchor,
                             "injection": _label(route, g.compound), "compound": r.compound, "formula": r.formula,
                             "expected_ppbv": r.expected_ppbv,
                             "koh_expected": r.expected_ppbv * M_PER_PPB * k.get(r.compound, np.nan),
                             "carbon_expected": 0.0 if r.compound == "CO" else r.expected_ppbv * carbons(r.formula)})
    return pd.DataFrame(rows)


def _inorganic_koh(day: str, a, b) -> float:
    """kOH of the measured CO, NO, NO2 and HONO, mean over [a, b)."""
    total = 0.0
    for name, kk in K_INORG.items():
        s = series(day, name)
        v = _mean(s, a, b)[0] if s is not None else np.nan
        total += 0.0 if np.isnan(v) else max(v, 0.0) * M_PER_PPB * kk
    return total


def steps(what: str, inj: pd.DataFrame | None = None) -> pd.DataFrame:
    """Measured and expected step of every dark injection. ``what``: 'koh' or 'toc'."""
    inj = dark_injections() if inj is None else inj
    col = {"koh": "koh_expected", "toc": "carbon_expected"}[what]
    name = {"koh": "kOH", "toc": "TOC"}[what]
    minute = pd.Timedelta(minutes=1)
    rows = []
    for (exp, day, anchor), d in inj.groupby(["experiment", "date", "anchor"], sort=False):
        s = series(day, name)
        if s is None:
            continue
        ts = lambda hm: pd.Timestamp(f"{day} {hm}")                 # noqa: E731
        ev = d.groupby(["time_utc", "injection"], sort=True)[col].sum().reset_index()
        ev = ev[ev[col] > 0]
        groups: list[list] = []                                     # merge injections that are close together
        for r in ev.itertuples():
            if groups and (ts(r.time_utc) - ts(groups[-1][-1].time_utc)) < MERGE_MIN * minute:
                groups[-1].append(r)
            else:
                groups.append([r])
        ends = [ts(g[0].time_utc) for g in groups[1:]] + [ts(anchor)]
        for g, end in zip(groups, ends):
            t_first, t_last = ts(g[0].time_utc), ts(g[-1].time_utc)
            b0, b1 = t_first - PLATEAU[what] * minute, t_first - 0.5 * minute
            a0, a1 = max(end - PLATEAU[what] * minute, t_last + SETTLE[what] * minute), end - 0.5 * minute
            before, nb = _mean(s, b0, b1)
            after, na = _mean(s, a0, a1)
            expected = sum(getattr(r, col) for r in g)
            # scatter of the two plateaus, at least NOISE of the level (few points give a poor standard deviation)
            sd_b = max(_sd(s, b0, b1), NOISE[what] * abs(before)) if nb else np.nan
            sd_a = max(_sd(s, a0, a1), NOISE[what] * abs(after)) if na else np.nan
            row = {"experiment": exp, "date": day, "time_utc": g[0].time_utc,
                   "injection": " + ".join(r.injection for r in g), "members": [(r.time_utc, r.injection) for r in g],
                   "expected": expected, "before": before, "after": after, "measured": after - before,
                   "uncertainty": float(np.hypot(sd_b, sd_a)), "n_before": nb, "n_after": na}
            if what == "koh":
                row["inorganic"] = _inorganic_koh(day, a0, a1) - _inorganic_koh(day, b0, b1)
            rows.append(row)
    t = pd.DataFrame(rows)
    if t.empty:
        return t
    ok = (t.n_before > 0) & (t.n_after > 0)
    t["factor"] = np.where(ok, t.measured / t.expected, np.nan)
    t["factor_unc"] = np.where(ok, t.uncertainty / t.expected, np.nan)
    # a step counts when it stands clear of the scatter of its two plateaus
    t["usable"] = ok & (t.expected >= MIN_EXPECTED[what]) & (t.expected >= CLEAR * t.uncertainty)
    if what == "toc":
        t["usable"] &= ~t.date.isin(EXCLUDE_TOC)
    else:                                   # the factor if the measured rise of CO, NO, NO2 and HONO is taken off first
        t["factor_without_inorganic"] = np.where(ok, (t.measured - t.inorganic) / t.expected, np.nan)
    return t


def factors(t: pd.DataFrame) -> dict[tuple[str, str, str], float]:
    """(date, time_utc, injection) -> measured / expected, for the usable steps."""
    out = {}
    for r in t[t.usable].itertuples():
        for tm, name in r.members:
            out[(r.date, tm, name)] = r.factor
    return out


def mean_factors(t: pd.DataFrame) -> pd.Series:
    """Mean factor per kind of injection (Mix A, Mix B, ...) over its usable single steps."""
    u = t[t.usable & ~t.injection.str.contains(r" \+ ")]
    return u.groupby("injection").factor.mean()


def factors_everywhere(t: pd.DataFrame, inj: pd.DataFrame | None = None) -> tuple[dict, pd.DataFrame]:
    """A factor for every dark injection: its own step where usable, else the mean factor of that
    kind of injection, else 1. Returns the dict for ``adjusted_log`` and a table saying which."""
    inj = dark_injections() if inj is None else inj
    own, mean = factors(t), mean_factors(t)
    out, rows = {}, []
    for (exp, day, tm, name), _ in inj.groupby(["experiment", "date", "time_utc", "injection"], sort=False):
        key = (day, tm, name)
        if key in own:
            f, src = own[key], "own step"
        elif name in mean.index:
            f, src = float(mean[name]), "mean of the measured steps"
        else:
            f, src = 1.0, "not adjusted"
        out[key] = f
        rows.append({"experiment": exp, "date": day, "time_utc": tm, "injection": name, "factor": f, "source": src})
    return out, pd.DataFrame(rows)


def carbon_totals(t_koh: pd.DataFrame, inj: pd.DataFrame | None = None) -> pd.DataFrame:
    """Organic carbon per dark period: logged, kOH-adjusted, and the rise the TOC measured."""
    inj = dark_injections() if inj is None else inj
    f, _ = factors_everywhere(t_koh, inj)
    minute = pd.Timedelta(minutes=1)
    rows = []
    for (exp, day, anchor), d in inj.groupby(["experiment", "date", "anchor"], sort=False):
        d = d[d.carbon_expected > 0]
        s = series(day, "TOC")
        if d.empty or s is None or (day in EXCLUDE_TOC):
            continue
        first, end = pd.Timestamp(f"{day} {d.time_utc.min()}"), pd.Timestamp(f"{day} {anchor}")
        before, nb = _mean(s, first - PLATEAU["toc"] * minute, first - 0.5 * minute)
        after, na = _mean(s, end - PLATEAU["toc"] * minute, end)
        fac = np.array([f[(day, tm, name)] for tm, name in zip(d.time_utc, d.injection)])
        own = {(day, tm, name) in factors(t_koh) for tm, name in zip(d.time_utc, d.injection)}
        rows.append({"experiment": exp, "date": day, "logged": d.carbon_expected.sum(),
                     "koh_adjusted": float((d.carbon_expected * fac).sum()), "own_factors": True in own,
                     "toc_measured": after - before if nb and na else np.nan})
    return pd.DataFrame(rows)


# TOC days left out, with the reason
EXCLUDE_TOC = {"2026-07-09": "TOC baseline drops from 205 to 67 ppbC at the first injection (10:13)"}


def adjusted_log(f: dict, log: pd.DataFrame | None = None, only_adjusted: bool = False) -> pd.DataFrame:
    """The injection log with the expected ppbv multiplied by the factor of its injection."""
    log = (injection_log() if log is None else log).copy()
    grp = log.groupby(["date", "time_utc", "route"]).compound.transform(lambda s: _label(log.route[s.index[0]], s))
    fac = [f.get((d, t, g), np.nan) for d, t, g in zip(log.date, log.time_utc, grp)]
    log["factor"] = fac
    if only_adjusted:
        log = log[log.factor.notna() | log.expected_ppbv.isna()]
    log["expected_ppbv"] = log.expected_ppbv * log.factor.fillna(1.0)
    return log


# ---------------------------------------------------------------- CO, NO, NO2 and the HONO bubbler
def gas_steps() -> pd.DataFrame:
    """Logged against measured for every CO, NO and NO2 bottle injection, and what each HONO
    bubbler period added (HONO, NO, NO2). Steps: mean of the 5 min before against 5 min after."""
    log = injection_log()
    ev = load_events()
    minute = pd.Timedelta(minutes=1)
    rows = []

    ends = {}                                   # date -> ends of the dark periods (roof opening, first oxidant)
    for w in WINDOWS:
        if w.rule.startswith(DARK_RULES):
            ends.setdefault(w.date, []).append(pd.Timestamp(f"{w.date} {w.anchor}"))

    def step(day, name, t0, t1):
        """Mean of the 5 min before t0 against 5 min once the chamber is mixed (8-13 min after t1,
        or the 5 min before the dark period ends if that comes first)."""
        s = series(day, name)
        if s is None:
            return np.nan
        a0, a1 = t1 + 8 * minute, t1 + 13 * minute
        for end in ends.get(day, []):
            if t1 < end < a1:
                a0, a1 = max(t1 + 4 * minute, end - 5 * minute), end
        b, nb = _mean(s, t0 - 6 * minute, t0 - 0.5 * minute)
        a, na = _mean(s, a0, a1)
        return a - b if nb >= 1 and na >= 3 else np.nan

    gases = log[log.compound.isin(["CO", "NO", "NO2"]) & log.route.eq("Gas bottle")]
    for r in gases.itertuples():
        t0 = pd.Timestamp(f"{r.date} {r.time_utc}")
        t1 = t0 + pd.Timedelta(seconds=float(r.amount))
        roof = series(r.date, "roof")                   # roof_all: 1 closed, 0 open
        o3 = ozone(r.date)
        row = {"experiment": r.experiment, "date": r.date, "time_utc": r.time_utc, "kind": r.compound + " bottle",
               "logged_ppbv": r.expected_ppbv,
               "roof_open": bool(roof is not None and _mean(roof, t0, t1 + 13 * minute)[0] < 0.5),
               "o3_ppbv": _mean(o3, t0 - 6 * minute, t0)[0] if o3 is not None else np.nan}
        if r.compound == "CO":
            row["measured_ppbv"] = step(r.date, "CO", t0, t1)
        else:
            row["NO"], row["NO2"] = step(r.date, "NO", t0, t1), step(r.date, "NO2", t0, t1)
            row["measured_ppbv"] = row["NO"] + row["NO2"]          # as NOx: NO and NO2 interconvert in light or with O3
        rows.append(row)
    for e in ev[ev.kind == "hono"].itertuples():
        t0, t1 = pd.Timestamp(f"{e.date} {e.time_utc}"), pd.Timestamp(f"{e.date} {e.end_utc}")
        row = {"experiment": e.experiment, "date": e.date, "time_utc": e.time_utc, "end_utc": e.end_utc,
               "kind": "HONO bubbler", "logged_ppbv": np.nan}
        for name in ("HONO", "NO", "NO2"):
            row[name] = step(e.date, name, t0, t1)
        row["measured_ppbv"] = row["NO"] + row["NO2"]
        rows.append(row)
    t = pd.DataFrame(rows).sort_values(["date", "time_utc"]).reset_index(drop=True)
    t["ratio"] = t.measured_ppbv / t.logged_ppbv
    return t


def start_conditions() -> pd.DataFrame:
    """Measured NO, NO2, HONO, CO, O3 and kOH, and TOC, as the mean of the 10 min before each dark period ends."""
    rows = []
    for w in WINDOWS:
        if not w.rule.startswith(DARK_RULES):
            continue
        end = pd.Timestamp(f"{w.date} {w.anchor}")
        row = {"experiment": w.experiment, "date": w.date, "until_utc": w.anchor, "what_follows": w.rule}
        for name in ("NO", "NO2", "HONO", "CO", "O3", "kOH", "TOC"):
            s = ozone(w.date) if name == "O3" else series(w.date, name)
            row[name] = _mean(s, end - pd.Timedelta(minutes=10), end)[0] if s is not None else np.nan
        rows.append(row)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    pd.set_option("display.width", 250, "display.max_rows", 500, "display.max_columns", 30)
    OUTPUT_DIR.mkdir(exist_ok=True)
    show = lambda t: t.drop(columns=["members"], errors="ignore").round(2).to_string(index=False)   # noqa: E731
    for what in ("koh", "toc"):
        t = steps(what)
        t.drop(columns=["members"]).to_csv(OUTPUT_DIR / f"steps_{what}.csv", index=False, float_format="%.4g")
        print(f"== {what}: measured against expected step\n{show(t)}\n")
    g = gas_steps()
    g.to_csv(OUTPUT_DIR / "steps_trace_gases.csv", index=False, float_format="%.4g")
    print("== CO, NO, NO2 and the HONO bubbler\n" + show(g) + "\n")
    c = start_conditions()
    c.to_csv(OUTPUT_DIR / "start_conditions.csv", index=False, float_format="%.4g")
    print("== measured before the dark period ends\n" + show(c))
