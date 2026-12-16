"""OH from the decay of the injected compounds, as measured by the PTR-ToF-MS.

A compound that is lost only to OH and to dilution follows

    d ln C / dt = -(k_OH [OH] + k_dil + k_O3 [O3] + k_NO3 [NO3])

Only the relative change of the signal enters, so no calibration is needed: a known
k_OH is enough. Three ways to get at OH are implemented.

    1  single tracer    ``exposure``        the signal, corrected for dilution (chamber flow)
                                            and for the O3 reaction (measured O3), gives the OH
                                            exposure, the integral of [OH] over time
    2  tracer pair      ``pair_exposure``   the ratio of two tracers; dilution cancels, so the
                                            chamber flow is not needed
    3  all tracers      ``joint_oh``        the loss rate of every tracer against its k_OH: the
                                            slope is [OH], the intercept is the loss that all
                                            share (dilution), checked against the chamber flow

OH is the slope of the exposure against time (``mean_oh``, ``oh_timeseries``). Where LIF OH
is archived, the tracer exposure is compared with the integral of the LIF OH (``summary``).

NO3 is not measured. ``chamber`` holds an upper limit from the steady state of
NO2 + O3 against photolysis and NO; ``summary`` gives the share of the loss it could explain.

Isomers share a PTR signal: the C8 aromatics and the monoterpenes are treated as the injected
mixture, each isomer with its own rate constants.

    python oh_from_decays.py        # table in the terminal, CSVs in output/

Figures: ``oh_from_decays_figures.py``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

import injection_adjustment as ia
from injections import OUTPUT_DIR, injection_log
from ptr_vs_injections import archive_dir, canon, ptr_series

K_BOLTZ = 1.380649e-23
T_REF = 298.15

# Rate constants with OH, O3 and NO3 at 298 K (cm3 s-1), their relative uncertainties and the
# sources are in rate_constants.csv, one row per injected compound. Empty cells: no reaction (0).
# k_OH(T) = k_OH(298 K) x exp(B (1/T - 1/298.15)) with B = oh_b_K; the period mean temperature is used.
RATES_FILE = Path(__file__).with_name("rate_constants.csv")
K_NO2_O3 = (1.4e-13, 2470.0)        # NO2 + O3 -> NO3, A exp(-B/T)
K_NO3_NO = 2.6e-11                  # NO3 + NO
DILUTION_SD = 0.01      # h-1: uncertainty of the dilution rate (acetonitrile decays about this much faster than the flow)
K_OH_MIN = 5e-13        # cm3 s-1: slower tracers show the dilution, not OH
WINDOW_MIN = 45         # minutes: window of the moving slope in the OH series

SETTLE_MIN = 5.0        # minutes after an injection before the signal is used
REF_MIN = 10.0          # minutes averaged for the reference signal
SMOOTH_MIN = 5.0        # running median of the PTR signal (half width)
FLOOR_FRACTION = 0.25   # the decay is followed down to this fraction of the start signal; below it
                        # fragments of other compounds on the same mass flatten the decay (isoprene, propene)
MIN_SIGNAL_NOISE = 40.0 # the start signal must be at least this many times the scatter
RISE = 1.25             # a rise above this x the lowest signal so far ends the decay (new injection)
J_SUNLIT = 5e-4         # jNO2 (s-1) above which the chamber counts as sunlit
MIN_PERIOD_MIN = 45.0
DILUTION_TOLERANCE = 0.03   # h-1: the acetonitrile loss and the flow dilution should agree this well


@dataclass(frozen=True)
class Tracer:
    name: str
    formula: str
    compounds: tuple[str, ...]      # names in the injection log that share this PTR signal
    role: str = "clock"             # "clock": OH tracer; "dilution": reacts too slowly, shows the dilution
    note: str = ""


TRACERS = [
    Tracer("Toluene", "C7H8", ("Toluene",)),
    Tracer("C8 aromatics", "C8H10", ("m-xylene", "o-xylene", "Ethyl Benzene")),
    Tracer("Propene", "C3H6", ("Propene",), note="m/z 43.054 also carries fragments of other compounds"),
    Tracer("Furan", "C4H4O", ("Furan",)),
    Tracer("Isoprene", "C5H8", ("Isoprene",)),
    Tracer("Monoterpenes", "C10H16", ("a-pinene", "b-Pinene", "d-Limonene"), note="large O3 correction"),
    Tracer("2,5-Dimethylfuran", "C6H8O", ("2,5-dimethylfuran",), note="large O3 correction"),
    Tracer("Benzene", "C6H6", ("benzene",), role="dilution"),
    Tracer("Acetonitrile", "C2H3N", ("acetonitrile",), role="dilution"),
]
BY_NAME = {t.name: t for t in TRACERS}


def tracer(t: str | Tracer) -> Tracer:
    return t if isinstance(t, Tracer) else BY_NAME[t]


# ---------------------------------------------------------------- the chamber on a 1 min grid
def _file(day: str, name: str) -> pd.DataFrame | None:
    hits = list(archive_dir().glob(f"*/{day}.{name}.csv"))
    if not hits:
        return None
    d = pd.read_csv(hits[0], comment="#", parse_dates=["time_utc"]).set_index("time_utc").sort_index()
    d.columns = [c.split(" [")[0] for c in d.columns]
    return d.apply(pd.to_numeric, errors="coerce")


def _grid(s: pd.Series | None, index: pd.DatetimeIndex, gap_min: int = 20) -> pd.Series:
    if s is None or s.dropna().empty:
        return pd.Series(np.nan, index=index)
    return s.dropna().resample("1min").mean().reindex(index).interpolate("time", limit=gap_min, limit_area="inside")


@lru_cache(maxsize=None)
def chamber(day: str) -> pd.DataFrame:
    """Per minute: dilution (s-1), temperature (K), air density, roof, O3, NO, NO2 and an upper
    limit of NO3 (all cm-3), jNO2 and LIF OH (cm-3) where archived."""
    ch = ia.load(day, "chamber")
    if ch is None:
        raise FileNotFoundError(f"no SAPHIR.collected.all_param file for {day}")
    idx = pd.date_range(day, periods=1440, freq="1min")
    c = pd.DataFrame(index=idx)
    c["k_dil"] = _grid(ch["dilution"], idx) / 3600.0
    c["T"] = _grid(ch["TK_M_SAPHIR"], idx)
    c["air"] = _grid(ch["p_SAPHIR"], idx) * 100.0 / (K_BOLTZ * c["T"]) * 1e-6
    c["roof_open"] = _grid(ch["roof_all"], idx) < 0.5
    for name, s in (("O3", ia.ozone(day)), ("NO", ia.series(day, "NO")), ("NO2", ia.series(day, "NO2"))):
        c[name] = _grid(s, idx).clip(lower=0.0) * 1e-9 * c["air"]
    j = _file(day, "JVALUES.FZJ")
    c["jNO2"] = _grid(j["jNO2_SAPHIR"], idx) if j is not None else np.nan
    j_no3 = _grid(j["jNO3_M_SAPHIR"] + j["jNO3_R_SAPHIR"], idx) if j is not None else np.nan
    # steady state without the losses to VOC and N2O5, so an upper limit; only where there is a sink
    sink = j_no3 + K_NO3_NO * c["NO"]
    source = K_NO2_O3[0] * np.exp(-K_NO2_O3[1] / c["T"]) * c["NO2"] * c["O3"]
    c["NO3_max"] = (source / sink).where(sink > 1e-3)
    lif = _file(day, "SAPHIR.LIF.ROx")
    c["OH_LIF"] = _grid(lif["OH_LIF"] if lif is not None else None, idx)
    return c


def sunlit_periods(day: str) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Stretches with the roof open in daylight (jNO2; 04:00 to 19:30 UTC where no J-values exist)."""
    c = chamber(day)
    light = c["jNO2"] > J_SUNLIT if c["jNO2"].notna().any() else \
        pd.Series((c.index.hour * 60 + c.index.minute >= 240) & (c.index.hour * 60 + c.index.minute < 1170), index=c.index)
    on = (c["roof_open"] & light).astype(int)
    on = on.rolling(11, center=True, min_periods=1).median().round().astype(int)     # ignore gaps of a few minutes
    edges = on.diff().fillna(on.iloc[0])
    starts, ends = list(on.index[edges > 0]), list(on.index[edges < 0])
    if len(ends) < len(starts):
        ends.append(on.index[-1])
    return [(a, b) for a, b in zip(starts, ends) if (b - a) >= pd.Timedelta(minutes=MIN_PERIOD_MIN)]


def _cum(rate: pd.Series) -> pd.Series:
    """Integral over time (s) of a per-minute series; gaps count as the last known value."""
    return (rate.ffill().fillna(0.0) * 60.0).cumsum()


# ---------------------------------------------------------------- the tracer signal
@lru_cache(maxsize=None)
def _log() -> pd.DataFrame:
    return injection_log()


_CACHE: dict = {}


@lru_cache(maxsize=None)
def experiment(day: str) -> str:
    """The experiment of a day, from the archive folder of its PTR file (e.g. 'E03'); '' if none."""
    for p in archive_dir().glob(f"*/{day}.PTRMS.FZJ.csv"):
        m = re.search(r"_(E\d\d)_", p.parent.name)
        if m:
            return m.group(1)
    return ""


def _injected_in_experiment(day: str, tr: "Tracer", before_day_only: bool = False) -> pd.DataFrame:
    log = _log()
    d = log[(log.experiment == experiment(day)) & log.compound.isin(tr.compounds)]
    return d[d.date < day] if before_day_only else d


@lru_cache(maxsize=None)
def rates() -> pd.DataFrame:
    """rate_constants.csv, indexed by the compound name of the injection log."""
    return pd.read_csv(RATES_FILE, comment="#").set_index("compound")


@lru_cache(maxsize=None)
def _rate(compound: str) -> dict:
    """k_oh, k_o3, k_no3 (cm3 s-1 at 298 K), their relative uncertainties u_oh, u_o3, u_no3 and oh_b (K)."""
    r = rates().loc[compound]
    num = lambda col, default=0.0: float(r[col]) if pd.notna(r[col]) else default      # noqa: E731
    return {"k_oh": num("k_oh"), "u_oh": num("u_oh_rel", 0.2), "oh_b": num("oh_b_K"),
            "k_o3": num("k_o3"), "u_o3": num("u_o3_rel", 0.3), "k_no3": num("k_no3"), "u_no3": num("u_no3_rel", 0.3)}


def _k(compound: str, temp: float = T_REF) -> tuple[float, float, float]:
    r = _rate(compound)
    return r["k_oh"] * np.exp(r["oh_b"] * (1.0 / temp - 1.0 / T_REF)), r["k_o3"], r["k_no3"]


def _injections(day: str, tr: Tracer) -> pd.DataFrame:
    log = _log()
    d = log[(log.date == day) & log.compound.isin(tr.compounds)].copy()
    d["t"] = pd.to_datetime(day + " " + d.time_utc)
    return d


def composition(day: str, tr: Tracer, before: pd.Timestamp) -> dict[str, float] | None:
    """Share of each isomer in the signal, from the amounts injected that day before ``before``."""
    if len(tr.compounds) == 1:
        return {tr.compounds[0]: 1.0}
    d = _injections(day, tr)
    d = d[(d.t < before) & (d.expected_ppbv > 0)]
    total = d.expected_ppbv.sum()
    if not total:
        return None
    return (d.groupby("compound").expected_ppbv.sum() / total).to_dict()


def signal(day: str, tr: Tracer | str, smooth_min: float = SMOOTH_MIN) -> tuple[pd.Series, float] | None:
    """The PTR signal per minute as a running median, minus the background before the first
    injection of the day, and the scatter (standard deviation) of the smoothed signal."""
    tr = tracer(tr)
    key = ("signal", day, tr.name, smooth_min)
    if key not in _CACHE:
        _CACHE[key] = _signal(day, tr, smooth_min)
    return _CACHE[key]


def _signal(day: str, tr: Tracer, smooth_min: float):
    raw = ptr_series(day, tr.formula)
    if raw is None or raw.dropna().empty:
        return None
    raw = raw.dropna()
    inj = _injections(day, tr)
    bkg = 0.0
    earlier = _injected_in_experiment(day, tr, before_day_only=True)
    if len(inj) and earlier.empty:                 # on a later day of an experiment the chamber is not clean
        w = raw[(raw.index >= inj.t.min() - pd.Timedelta(minutes=REF_MIN)) & (raw.index < inj.t.min())]
        bkg = float(w.mean()) if len(w) >= 3 else 0.0
    s = raw.resample("1min").mean() - bkg
    n = int(2 * smooth_min + 1)
    smooth = s.rolling(n, center=True, min_periods=max(2, n // 2)).median()
    noise = 1.4826 * float(raw.diff().abs().median()) / np.sqrt(2.0) / np.sqrt(2.0 * n) * 1.25
    return smooth, noise


def segments(day: str, tr: Tracer | str) -> list[dict]:
    """The stretches of the day over which the decay of a tracer can be followed: every sunlit
    period, split where the tracer was injected again. A continuous injection rules the tracer out."""
    tr = tracer(tr)
    key = ("segments", day, tr.name)
    if key not in _CACHE:
        _CACHE[key] = _segments(day, tr)
    return _CACHE[key]


def _segments(day: str, tr: Tracer) -> list[dict]:
    inj = _injections(day, tr)
    if (inj.rate_ppbv_per_h > 0).any() or _injected_in_experiment(day, tr).empty:
        return []                                   # continuous injection, or never injected in this experiment
    c = chamber(day)
    out = []
    for a, b in sunlit_periods(day):
        cuts = sorted(t for t in inj.t if a - pd.Timedelta(minutes=SETTLE_MIN) < t < b)
        starts = [a] + [t + pd.Timedelta(minutes=SETTLE_MIN) for t in cuts]
        ends = cuts + [b]
        for k, (s0, s1) in enumerate(zip(starts, ends)):
            if s1 - s0 < pd.Timedelta(minutes=MIN_PERIOD_MIN):
                continue
            last = inj.t[inj.t < s0].max() if (inj.t < s0).any() else None
            r0 = s0 - pd.Timedelta(minutes=REF_MIN)
            dark = k == 0 and not c["roof_open"][r0:s0 - pd.Timedelta(minutes=1)].any()
            if dark:                                # plateau in the dark chamber, after the last injection
                if last is not None:
                    r0 = max(r0, last + pd.Timedelta(minutes=3))
                ref = (r0, s0)
            else:                                   # already in the light: the first minutes are the reference
                ref = (s0, s0 + pd.Timedelta(minutes=REF_MIN))
            out.append({"start": s0, "end": s1, "ref": ref, "dark_reference": dark})
    return out


def _solve(ratio: np.ndarray, frac: np.ndarray, k_oh: np.ndarray, other: np.ndarray) -> np.ndarray:
    """OH exposure E from ratio = sum_i frac_i exp(-k_oh_i E - other_i), by bisection."""
    lo, hi = np.full(ratio.shape, -5e11), np.full(ratio.shape, 5e13)
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        model = (frac * np.exp(-np.outer(mid, k_oh) - other)).sum(axis=1)
        high = model > ratio                       # model too high: more exposure needed
        lo, hi = np.where(high, mid, lo), np.where(high, hi, mid)
    return 0.5 * (lo + hi)


def exposure(day: str, tr: Tracer | str, seg: dict | None = None, correct_o3: bool = True,
             correct_no3: bool = False, dilution: str | None = "flow",
             smooth_min: float = SMOOTH_MIN) -> pd.DataFrame | None:
    """Method 1. OH exposure (cm-3 s) from one tracer over one segment (default: the first of the day).

    ``dilution``: "flow" corrects with the chamber flow; the name of a single-compound tracer
    (e.g. "Acetonitrile") divides by the signal of that tracer instead, which is method 2; None
    leaves the dilution in.

    Columns: ``signal`` (ppbv, background subtracted), ``ratio`` (signal / start, corrected for
    dilution), ``exposure``, and the integrals used for the corrections. Rows end where the signal
    falls below ``FLOOR_FRACTION`` of the start or rises again (an injection that is not in the log).
    ``correct_no3`` subtracts the upper limit of the NO3 reaction, so it gives a lower limit of OH."""
    tr = tracer(tr)
    segs = segments(day, tr)
    if seg is None and not segs:
        return None
    seg = seg or segs[0]
    key = ("exposure", day, tr.name, seg["start"], seg["end"], correct_o3, correct_no3, dilution, smooth_min)
    if key not in _CACHE:
        _CACHE[key] = _exposure(day, tr, seg, correct_o3, correct_no3, dilution, smooth_min)
    return _CACHE[key]


def _reference(day: str, name: str, seg: dict, index: pd.DatetimeIndex, smooth_min: float):
    """Signal of the reference tracer relative to its start, and its rate constants; None if unusable."""
    ref = tracer(name)
    got = signal(day, ref, smooth_min)
    if got is None or len(ref.compounds) != 1:
        return None
    s, noise = got
    inj = _injections(day, ref)
    if ((inj.t > seg["ref"][0]) & (inj.t < seg["end"])).any():
        return None                                 # the reference was injected during the decay
    start = s[seg["ref"][0]:seg["ref"][1] - pd.Timedelta(minutes=1)].mean()
    if not np.isfinite(start) or start < MIN_SIGNAL_NOISE * noise:
        return None
    return (s.reindex(index) / start), ref.compounds[0]


def _exposure(day, tr, seg, correct_o3, correct_no3, dilution, smooth_min):
    got = signal(day, tr, smooth_min)
    if got is None:
        return None
    s, noise = got
    c = chamber(day)
    comp = composition(day, tr, seg["start"]) if seg["dark_reference"] or len(tr.compounds) == 1 else None
    if comp is None:
        return None                                 # isomer mixture of unknown composition
    ref = s[seg["ref"][0]:seg["ref"][1] - pd.Timedelta(minutes=1)].mean()
    floor = FLOOR_FRACTION * ref
    if not np.isfinite(ref) or ref < MIN_SIGNAL_NOISE * noise:
        return None                                 # too little of the tracer in the chamber
    t0 = seg["start"] if seg["dark_reference"] else seg["ref"][0] + (seg["ref"][1] - seg["ref"][0]) / 2
    w = slice(t0, seg["end"])
    d = pd.DataFrame({"signal": s[w]}).dropna()
    if len(d) < 10:
        return None
    cc = c.loc[d.index]
    zero = lambda x: x - x.loc[d.index[0]]                                  # noqa: E731
    d["dilution"] = zero(_cum(c["k_dil"]))[d.index]
    d["o3"] = zero(_cum(c["O3"]))[d.index]
    d["no3_max"] = zero(_cum(c["NO3_max"]))[d.index]
    names = list(comp)
    ks = np.array([_k(n, float(cc["T"].mean())) for n in names])
    d["ratio"] = d.signal / ref
    if dilution == "flow":
        d["ratio"] *= np.exp(d.dilution)
    elif dilution:
        got_ref = _reference(day, dilution, seg, d.index, smooth_min)
        if got_ref is None:
            return None
        d["ratio"] /= got_ref[0]
        ks = ks - np.array(_k(got_ref[1], float(cc["T"].mean())))      # the reference reacts too, slowly
        d = d.dropna(subset=["ratio"])
        d = d[d.ratio > 0]
    low = d.signal < floor
    rise = d.signal > RISE * d.signal.cummin() + 3.0 * noise
    stop = (low | rise).idxmax() if (low | rise).any() else None
    other = np.zeros((len(d), len(names)))
    if correct_o3:
        other += np.outer(d.o3.to_numpy(), ks[:, 1])
    if correct_no3:
        other += np.outer(d.no3_max.to_numpy(), ks[:, 2])
    d["exposure"] = _solve(d.ratio.to_numpy(), np.array([comp[n] for n in names]), ks[:, 0], other)
    if stop is not None:
        d = d[d.index < stop]
    d.attrs.update(tracer=tr.name, day=day, reference=float(ref), floor=float(floor), composition=comp,
                   k_oh=float(sum(comp[n] * k[0] for n, k in zip(names, ks))),
                   k_o3=float(sum(comp[n] * k[1] for n, k in zip(names, ks))),
                   k_no3=float(sum(comp[n] * k[2] for n, k in zip(names, ks))),
                   ended="signal rose again" if stop is not None and rise.loc[stop] else
                         "signal at the floor" if stop is not None else "end of the period")
    return d if len(d) >= 10 else None


def pair_exposure(day: str, fast: Tracer | str, slow: Tracer | str, seg: dict | None = None,
                  correct_o3: bool = True, smooth_min: float = SMOOTH_MIN) -> pd.DataFrame | None:
    """Method 2. OH exposure from the ratio of two single-compound tracers; dilution cancels."""
    fast, slow = tracer(fast), tracer(slow)
    if len(slow.compounds) != 1:
        raise ValueError("the slow tracer of a pair must be a single compound")
    d = exposure(day, fast, seg, correct_o3=correct_o3, dilution=slow.name, smooth_min=smooth_min)
    if d is not None:
        d.attrs["tracer"] = f"{fast.name} / {slow.name}"
    return d


# ---------------------------------------------------------------- OH from the exposure
def mean_oh(exp: pd.DataFrame | pd.Series, a=None, b=None) -> float:
    """Mean OH (cm-3) between ``a`` and ``b``: the slope of the exposure against time."""
    e = exp["exposure"] if isinstance(exp, pd.DataFrame) else exp
    e = e[a:b].dropna()
    if len(e) < 10:
        return np.nan
    t = (e.index - e.index[0]).total_seconds().to_numpy()
    return float(np.polyfit(t, e.to_numpy(), 1)[0])


def oh_timeseries(exp: pd.DataFrame | pd.Series, window_min: int = 60, step_min: int = 15) -> pd.Series:
    """OH (cm-3) as the slope of the exposure in a moving window; the time is the window centre."""
    e = (exp["exposure"] if isinstance(exp, pd.DataFrame) else exp).dropna()
    out = {}
    half = pd.Timedelta(minutes=window_min / 2)
    t = e.index[0] + half
    while t + half <= e.index[-1] + pd.Timedelta(minutes=1):
        out[t] = mean_oh(e, t - half, t + half)
        t += pd.Timedelta(minutes=step_min)
    return pd.Series(out, dtype=float)


def lif_exposure(day: str, index: pd.DatetimeIndex) -> pd.Series | None:
    """Integral of the LIF OH on ``index``, from its first point; None without LIF or with gaps > 20 min."""
    oh = chamber(day)["OH_LIF"]
    w = oh[index[0]:index[-1]]
    if w.isna().mean() > 0.1:
        return None
    return (w.fillna(0.0) * 60.0).cumsum().reindex(index)


def joint_oh(day: str, start, end, tracers=None, correct_o3: bool = True, min_tracers: int = 4) -> dict | None:
    """Method 3. Loss rate of every tracer between ``start`` and ``end`` against its k_OH.

    The loss rate is the slope of ln(signal), minus the O3 reaction. Slope of the fit: OH (cm-3).
    Intercept: the loss all tracers share (s-1), to compare with ``dilution`` from the chamber flow."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    c = chamber(day)[start:end]
    rows = []
    for tr in (tracers or [t for t in TRACERS if len(t.compounds) == 1]):
        tr = tracer(tr)
        seg = next((s for s in segments(day, tr) if s["start"] <= start + pd.Timedelta(minutes=1) and s["end"] >= end), None)
        e = exposure(day, tr, seg, correct_o3=False, dilution=None) if seg else None
        if e is None:
            continue
        ln = np.log(e.ratio[start:end].where(e.ratio > 0)).dropna()
        if len(ln) < 0.8 * len(c):
            continue                                # the tracer does not cover the window
        slope = np.polyfit((ln.index - ln.index[0]).total_seconds(), ln.to_numpy(), 1)[0]
        k = _k(tr.compounds[0], float(c["T"].mean()))
        rows.append({"tracer": tr.name, "k_oh": k[0],
                     "loss": -slope - (k[1] * float(c["O3"].mean()) if correct_o3 else 0.0)})
    if len(rows) < min_tracers:
        return None
    t = pd.DataFrame(rows)
    (oh, icpt), cov = np.polyfit(t.k_oh, t.loss, 1, cov=True) if len(t) > 2 else (np.polyfit(t.k_oh, t.loss, 1), np.full((2, 2), np.nan))
    return {"start": start, "end": end, "oh": float(oh), "oh_sd": float(np.sqrt(cov[0, 0])),
            "shared_loss": float(icpt), "shared_loss_sd": float(np.sqrt(cov[1, 1])),
            "dilution": float(c["k_dil"].mean()), "n": len(t), "tracers": t}


def joint_timeseries(day: str, seg_start, seg_end, window_min: int = 60, step_min: int = 30, **kw) -> pd.DataFrame:
    rows = []
    t = pd.Timestamp(seg_start)
    while t + pd.Timedelta(minutes=window_min) <= pd.Timestamp(seg_end):
        j = joint_oh(day, t, t + pd.Timedelta(minutes=window_min), **kw)
        if j:
            rows.append({"time": t + pd.Timedelta(minutes=window_min / 2), **{k: v for k, v in j.items() if k != "tracers"}})
        t += pd.Timedelta(minutes=step_min)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- tables
PAIRS = [("Toluene", "Acetonitrile"), ("C8 aromatics", "Acetonitrile"), ("Furan", "Acetonitrile"),
         ("Propene", "Acetonitrile"), ("Furan", "Toluene"), ("C8 aromatics", "Toluene")]


def _row(day, seg, name, method, e, c) -> dict:
    span = c.loc[e.index[0]:e.index[-1]]
    hours = (e.index[-1] - e.index[0]).total_seconds() / 3600.0
    row = {"date": day, "from_utc": f"{e.index[0]:%H:%M}", "to_utc": f"{e.index[-1]:%H:%M}", "hours": hours,
           "tracer": name, "method": method, "oh": mean_oh(e), "oh_lif": np.nan, "ratio_to_lif": np.nan}
    lif = lif_exposure(day, e.index)
    if lif is not None and lif.iloc[-1] > 0:
        row["oh_lif"] = float(span["OH_LIF"].mean())
        row["ratio_to_lif"] = float(np.polyfit(lif.to_numpy(), e["exposure"].to_numpy(), 1)[0])
    return row


def summary(day: str) -> pd.DataFrame:
    """One row per segment, tracer and method: mean OH, the LIF OH over the same time and their ratio
    (slope of the tracer exposure against the LIF exposure), and what O3 and NO3 could contribute."""
    c = chamber(day)
    rows = []
    for tr in TRACERS:
        for seg in segments(day, tr):
            e = exposure(day, tr, seg)
            if e is None:
                continue
            row = _row(day, seg, tr.name, "dilution tracer" if tr.role == "dilution" else "single", e, c)
            span = c.loc[e.index[0]:e.index[-1]]
            total = -np.polyfit((e.index - e.index[0]).total_seconds(), np.log(e.ratio.clip(lower=1e-6)), 1)[0]
            row.update(k_oh=e.attrs["k_oh"], signal_start_ppbv=e.attrs["reference"], ended=e.attrs["ended"],
                       o3_share=e.attrs["k_o3"] * float(span["O3"].mean()) / total if total > 0 else np.nan,
                       no3_share_max=e.attrs["k_no3"] * float(span["NO3_max"].mean()) / total if total > 0 else np.nan,
                       note=tr.note)
            if tr.role == "dilution":               # the decay without the dilution correction, against the chamber flow
                raw = exposure(day, tr, seg, dilution=None, correct_o3=False)
                row["observed_loss_per_h"] = -np.polyfit((raw.index - raw.index[0]).total_seconds(), np.log(raw.ratio), 1)[0] * 3600
                row["dilution_per_h"] = float(span["k_dil"].mean()) * 3600
                if e.attrs["k_oh"] < 5e-13:         # no measurable OH loss: only the dilution check
                    row.update(oh=np.nan, ratio_to_lif=np.nan)
            rows.append(row)
    for fast, slow in PAIRS:
        for seg in segments(day, fast):
            e = pair_exposure(day, fast, slow, seg)
            if e is not None:
                rows.append(_row(day, seg, f"{fast} / {slow}", "pair", e, c))
    for a, b in sunlit_periods(day):
        j = joint_timeseries(day, a, b)
        if len(j):
            lif = c.loc[j.time.iloc[0] - pd.Timedelta(minutes=30):j.time.iloc[-1] + pd.Timedelta(minutes=30), "OH_LIF"]
            rows.append({"date": day, "from_utc": f"{a:%H:%M}", "to_utc": f"{j.end.iloc[-1]:%H:%M}",
                         "hours": (j.end.iloc[-1] - a).total_seconds() / 3600.0, "tracer": "all single tracers",
                         "method": "joint", "oh": float(j.oh.mean()),
                         "oh_lif": float(lif.mean()) if lif.notna().mean() > 0.9 else np.nan,
                         "ratio_to_lif": float(j.oh.mean() / lif.mean()) if lif.notna().mean() > 0.9 else np.nan,
                         "observed_loss_per_h": float(j.shared_loss.mean()) * 3600, "dilution_per_h": float(j.dilution.mean()) * 3600})
    t = pd.DataFrame(rows)
    if t.empty:
        return t
    checks = {}
    for a, b in set(zip(t.from_utc, t.to_utc)):
        checks[(a, b)] = dilution_check(day, f"{day} {a}", f"{day} {b}")
    t["acetonitrile_loss_per_h"] = [checks[k][0] for k in zip(t.from_utc, t.to_utc)]
    t["flow_dilution_per_h"] = [checks[k][1] for k in zip(t.from_utc, t.to_utc)]
    # "yes" / "no", or "unknown" where there is too little acetonitrile to tell
    diff = (t.acetonitrile_loss_per_h - t.flow_dilution_per_h).abs()
    t["flow_dilution_ok"] = np.where(diff.isna(), "unknown", np.where(diff < DILUTION_TOLERANCE, "yes", "no"))
    return t.drop(columns=["observed_loss_per_h", "dilution_per_h"], errors="ignore")


def dilution_check(day: str, start, end) -> tuple[float, float]:
    """Loss rate of acetonitrile (it does not react) and the dilution from the chamber flow, both h-1."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    flow = float(chamber(day)["k_dil"][start:end].mean()) * 3600.0
    got = signal(day, "Acetonitrile")
    if got is None:
        return np.nan, flow
    s = got[0][start:end].dropna()
    if len(s) < 20 or s.iloc[:10].mean() < MIN_SIGNAL_NOISE * got[1] or s.min() <= 0:
        return np.nan, flow
    return float(-np.polyfit((s.index - s.index[0]).total_seconds(), np.log(s.to_numpy()), 1)[0] * 3600.0), flow


# ---------------------------------------------------------------- OH series with uncertainties
def _dilution_sd(day: str, seg: dict) -> float:
    """Uncertainty of the dilution rate (s-1): the difference between the acetonitrile loss and
    the chamber flow over the segment, and at least ``DILUTION_SD``."""
    loss, flow = dilution_check(day, seg["start"], seg["end"])
    return max(DILUTION_SD, 0.0 if np.isnan(loss) else abs(loss - flow)) / 3600.0


def tracer_oh(day: str, window_min: int = WINDOW_MIN, step_min: int = 15, fresh_only: bool = True,
              dilution: str = "flow") -> pd.DataFrame:
    """OH (cm-3) from every tracer through the day, one row per tracer and time, with what each
    source of error contributes (all cm-3, one standard deviation):

        u_fit       scatter of the signal: standard error of the slope of the exposure
        u_k         uncertainty of k_OH of the tracer
        u_dilution  uncertainty of the dilution rate, divided by k_OH
        u_o3        uncertainty of the O3 correction (k_O3 and 5 % on the measured O3)
        no3_max     OH that the upper limit of NO3 could account for; one-sided, OH would be lower

    ``dilution``: "flow" takes the dilution from the chamber flow; "Acetonitrile" divides every tracer
    by the acetonitrile signal instead (acetonitrile itself gives no OH: it does not react). The
    two differ by about 0.01 h-1, which is what ``u_dilution`` stands for in both cases.

    ``fresh_only`` keeps a tracer only where it was injected on that day before the sunlit period:
    what is left from the day before is too low and too mixed with products to follow. A tracer
    that gives clearly negative OH in a segment is left out of that segment."""
    c = chamber(day)
    half = pd.Timedelta(minutes=window_min / 2)
    n_smooth = 2 * SMOOTH_MIN + 1                   # neighbouring minutes share the running median
    rows = []
    for tr in TRACERS:
        for seg in segments(day, tr):
            e = exposure(day, tr, seg, dilution=dilution) if tr.name != dilution else None
            fresh = bool((_injections(day, tr).t < seg["start"]).any())
            if e is None or e.attrs["k_oh"] < K_OH_MIN or (fresh_only and not fresh):
                continue
            comp = e.attrs["composition"]
            rel = lambda col: float(sum(f * _rate(n)[col] for n, f in comp.items()))     # noqa: E731
            k_oh, k_o3, k_no3 = e.attrs["k_oh"], e.attrs["k_o3"], e.attrs["k_no3"]
            sd_dil = _dilution_sd(day, seg)
            seg_rows = []
            t = e.index[0] + half
            while t + half <= e.index[-1] + pd.Timedelta(minutes=1):
                w = e["exposure"][t - half:t + half].dropna()
                if len(w) >= 0.8 * window_min:
                    x = (w.index - w.index[0]).total_seconds().to_numpy()
                    (oh, _), cov = np.polyfit(x, w.to_numpy(), 1, cov=True)
                    span = c.loc[w.index[0]:w.index[-1]]
                    o3 = float(span["O3"].mean())
                    no3 = float(span["NO3_max"].mean())
                    seg_rows.append({
                        "date": day, "time_utc": t, "tracer": tr.name, "oh": float(oh),
                        "u_fit": float(np.sqrt(cov[0, 0] * n_smooth)),
                        "u_k": abs(float(oh)) * rel("u_oh"),
                        "u_dilution": sd_dil / k_oh,
                        "u_o3": k_o3 * o3 * np.hypot(rel("u_o3") if k_o3 else 0.0, 0.05) / k_oh if np.isfinite(o3) else 0.0,
                        "no3_max": k_no3 * no3 / k_oh if np.isfinite(no3) else np.nan,
                        "k_oh": k_oh, "fresh": fresh})
                t += pd.Timedelta(minutes=step_min)
            if seg_rows and min(r["oh"] for r in seg_rows) > -1e6:
                rows += seg_rows
    return pd.DataFrame(rows)


def average_oh(day: str, window_min: int = WINDOW_MIN, step_min: int = 15, min_tracers: int = 2,
               fresh_only: bool = True, dilution: str = "flow") -> pd.DataFrame:
    """OH (cm-3) as the weighted mean over the tracers, per time, with its uncertainty.

    Each tracer is weighted by 1 / variance. The parts of the uncertainty (one standard deviation):

        u_independent   scatter, k_OH and O3 correction, which differ from tracer to tracer
        u_dilution      the dilution, which shifts every tracer in the same direction
        u_spread        standard error from the disagreement between the tracers
        u_total         the larger of u_independent and u_spread, combined with u_dilution
        no3_max         one-sided: OH would be lower by up to this if NO3 were at its upper limit

    ``oh_min`` and ``oh_max`` are the lowest and highest single tracer."""
    t = tracer_oh(day, window_min, step_min, fresh_only, dilution)
    c = chamber(day)
    rows = []
    for time, g in (t.groupby("time_utc") if len(t) else []):
        if len(g) < min_tracers:
            continue
        level = max(float(g.oh.median()), 1e5)      # u_k from the common level, so that low values do not weigh more
        indep = np.sqrt(g.u_fit ** 2 + (g.u_k / g.oh.abs().clip(lower=1.0) * level) ** 2 + g.u_o3 ** 2)
        w = 1.0 / (indep ** 2 + g.u_dilution ** 2)
        w = w / w.sum()
        mean = float((w * g.oh).sum())
        u_indep = float(np.sqrt((w ** 2 * indep ** 2).sum()))
        u_dil = float((w * g.u_dilution).sum())
        n_eff = 1.0 / float((w ** 2).sum())
        u_spread = float(np.sqrt((w * (g.oh - mean) ** 2).sum() / max(n_eff - 1.0, 1e-9))) if n_eff > 1.05 else np.nan
        lif = c["OH_LIF"][time - pd.Timedelta(minutes=window_min / 2):time + pd.Timedelta(minutes=window_min / 2)]
        rows.append({"experiment": experiment(day), "date": day, "dilution_from": dilution.lower(), "time_utc": time, "oh": mean,
                     "u_total": float(np.hypot(np.nanmax([u_indep, u_spread]), u_dil)),
                     "u_independent": u_indep, "u_dilution": u_dil, "u_spread": u_spread,
                     "no3_max": float((w * g.no3_max.fillna(0.0)).sum()),
                     "oh_min": float(g.oh.min()), "oh_max": float(g.oh.max()), "n_tracers": len(g),
                     "tracers": ", ".join(g.tracer), "oh_lif": float(lif.mean()) if lif.notna().mean() > 0.8 else np.nan})
    return pd.DataFrame(rows)


def days() -> list[str]:
    """Days with PTR data and a sunlit period."""
    out = []
    for p in sorted(archive_dir().glob("*/*.PTRMS.FZJ.csv")):
        day = p.name[:10]
        try:
            if sunlit_periods(day):
                out.append(day)
        except FileNotFoundError:
            pass
    return out


def write_series() -> tuple[pd.DataFrame, pd.DataFrame]:
    """The OH series of every experiment: the weighted mean with its uncertainty, and every tracer,
    once with the dilution from the chamber flow and once with acetonitrile as the dilution reference."""
    OUTPUT_DIR.mkdir(exist_ok=True)
    refs = ("flow", "Acetonitrile")
    mean = pd.concat([average_oh(d, dilution=r) for r in refs for d in days()], ignore_index=True)
    each = pd.concat([tracer_oh(d, dilution=r).assign(dilution_from=r.lower()) for r in refs for d in days()], ignore_index=True)
    each.insert(0, "experiment", [experiment(d) for d in each.date])
    for name, table in (("oh_from_decays_average.csv", mean), ("oh_from_decays_tracers.csv", each)):
        table.to_csv(OUTPUT_DIR / name, index=False, float_format="%.4g", date_format="%Y-%m-%d %H:%M")
        print(f"Written: {OUTPUT_DIR / name}")
    return mean, each


if __name__ == "__main__":
    pd.set_option("display.width", 250, "display.max_rows", 500, "display.max_columns", 30)
    t = pd.concat([summary(d) for d in days()], ignore_index=True)
    OUTPUT_DIR.mkdir(exist_ok=True)
    t.to_csv(OUTPUT_DIR / "oh_from_decays.csv", index=False, float_format="%.4g")
    show = t.drop(columns=["note", "k_oh", "ended"]).copy()
    for col in ("oh", "oh_lif"):
        show[col] = (show[col] / 1e6).round(2)
    print("OH in 1e6 cm-3\n" + show.round(2).to_string(index=False))
    print(f"\nWritten: {OUTPUT_DIR / 'oh_from_decays.csv'}")
    write_series()
