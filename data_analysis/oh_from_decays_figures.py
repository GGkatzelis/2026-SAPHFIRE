"""PNG figures of the OH derived from tracer decays (``oh_from_decays.py``).

    python oh_from_decays_figures.py        # writes output/figures/oh_from_decays_*.png and the CSV

    1  OH through the day from every tracer, with the LIF OH where it is archived (one panel per day)
    2  tracer OH relative to LIF OH against the OH rate constant of the tracer
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates                                 # noqa: E402
import matplotlib.pyplot as plt                                   # noqa: E402
import numpy as np                                                # noqa: E402
import pandas as pd                                               # noqa: E402

import oh_from_decays as od                                       # noqa: E402
from injections import OUTPUT_DIR                                 # noqa: E402
from ptr_vs_injections_figures import AXIS, GRID, INK, INK2, MUTED, _frame   # noqa: E402

SURFACE = "#fcfcfb"
FIG_DIR = OUTPUT_DIR / "figures"
COLOURS = {"Toluene": "#2a78d6", "C8 aromatics": "#eb6834", "Propene": "#1baf7a", "Furan": "#eda100",
           "Isoprene": "#e87ba4", "Monoterpenes": "#008300", "2,5-Dimethylfuran": "#6250d6"}
MARKERS = {"Toluene": "o", "C8 aromatics": "s", "Propene": "^", "Furan": "D", "Isoprene": "v",
           "Monoterpenes": "P", "2,5-Dimethylfuran": "X"}
WINDOW_MIN, STEP_MIN = 60, 20

plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 11, "axes.titlesize": 12,
                     "axes.titleweight": "bold", "axes.titlelocation": "left", "figure.facecolor": SURFACE,
                     "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE, "axes.labelcolor": INK2,
                     "text.color": INK})


def _save(fig, name: str) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG_DIR / name, dpi=170)
    plt.close(fig)
    print("written", FIG_DIR / name)


def _experiment(day: str) -> str:
    return od.experiment(day)


def fig_timeseries(days: list[str], reference: str = "flow") -> None:
    """OH from every tracer in the first sunlit period of each day, as the slope of the exposure in a
    moving window. ``reference``: "flow" or the tracer used as dilution reference."""
    def period(day):
        """The first sunlit period in which the acetonitrile loss does not contradict the flow dilution."""
        fresh = {s["start"] for name in COLOURS for s in od.segments(day, name)
                 if s["dark_reference"] and len(od._injections(day, od.tracer(name)))}
        for a, b in od.sunlit_periods(day):         # only periods that start with freshly injected tracers
            loss, flow = od.dilution_check(day, a, b)
            if a in fresh and (np.isnan(loss) or abs(loss - flow) < od.DILUTION_TOLERANCE):
                return a, b
        return None

    def exposures(day):
        per = period(day)
        out = {}
        for name in COLOURS:
            seg = next((s for s in od.segments(day, name) if per and s["start"] == per[0] and s["dark_reference"]), None)
            e = od.exposure(day, name, seg, dilution=reference) if seg else None
            if e is not None and not (od.oh_timeseries(e, WINDOW_MIN, STEP_MIN) < -1e6).any():
                out[name] = e                       # a clearly negative OH means the signal is not the tracer
        return out

    days = [d for d in days if len(exposures(d)) >= 3]
    ncol = 3
    nrow = int(np.ceil(len(days) / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(16, 4.3 * nrow + 1.3), sharey=True, squeeze=False)
    top = 0.0
    for ax, day in zip(axes.flat, days):
        c = od.chamber(day)
        a, b = period(day)
        for name, e in exposures(day).items():
            oh = od.oh_timeseries(e, WINDOW_MIN, STEP_MIN) / 1e6
            if oh.empty:
                continue
            ax.plot(oh.index, oh, color=COLOURS[name], marker=MARKERS[name], markersize=5.5, linewidth=2,
                    markeredgecolor=SURFACE, markeredgewidth=0.8, label=name, zorder=3)
            top = max(top, float(oh.max()))
        lif = c["OH_LIF"][a:b].rolling(WINDOW_MIN, center=True, min_periods=WINDOW_MIN // 2).mean() / 1e6
        if lif.notna().any():
            ax.plot(lif.index, lif, color=INK, linewidth=2.4, label="LIF (measured)", zorder=4)
            top = max(top, float(lif.max()))
        ok = od.dilution_check(day, a, b)
        ax.set_title(f"{_experiment(day)} · {pd.Timestamp(day):%d %B}")
        acn = "not available" if np.isnan(ok[0]) else f"{ok[0]:.3f} h⁻¹"
        ax.text(0.99, 0.97, f"dilution {ok[1]:.3f} h⁻¹ (flow)\nacetonitrile loss {acn}", transform=ax.transAxes,
                ha="right", va="top", fontsize=9, color=MUTED)
        ax.axhline(0, color=AXIS, linewidth=1)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        ax.xaxis.set_major_locator(mdates.HourLocator(interval=2))
        ax.set_xlim(a, b)
        _frame(ax)
    for ax in axes.flat[len(days):]:
        ax.set_visible(False)
    for row in axes:
        row[0].set_ylabel("OH (10⁶ cm⁻³)")
    for ax in axes[-1]:
        ax.set_xlabel("Time (UTC)")
    axes[0, 0].set_ylim(-1.0, np.ceil(top * 1.08))
    handles, labels = {}, []
    for ax in axes.flat:
        for h, lab in zip(*ax.get_legend_handles_labels()):
            handles.setdefault(lab, h)
    order = [n for n in ["LIF (measured)", *COLOURS] if n in handles]
    fig.legend([handles[n] for n in order], order, loc="upper left", bbox_to_anchor=(0.008, 0.945 if nrow > 1 else 0.9),
               ncol=len(order), frameon=False, fontsize=10.5, handlelength=1.8, columnspacing=1.4)
    how = "chamber flow" if reference == "flow" else f"{reference.lower()} as reference"
    fig.suptitle("OH from the decay of injected tracers (PTR-ToF-MS)", x=0.012, ha="left", fontsize=15, fontweight="bold", color=INK)
    fig.text(0.012, 0.012, f"Slope of the OH exposure in a {WINDOW_MIN} min moving window. Dilution: {how}. O3 reaction subtracted with the measured O3. "
             f"Each tracer is followed until its signal is at {od.FLOOR_FRACTION:.0%} of the start.", fontsize=9.5, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 0.9 if nrow > 1 else 0.82))
    _save(fig, "oh_from_decays_timeseries.png" if reference == "flow" else f"oh_from_decays_timeseries_{reference.lower()}.png")


def fig_ratio(table: pd.DataFrame) -> None:
    """Tracer OH over LIF OH against k_OH of the tracer, for the days with LIF."""
    t = table[(table.method == "single") | (table.tracer == "Benzene")].dropna(subset=["ratio_to_lif"])
    t = t[(t.flow_dilution_ok == "yes") & (t.ratio_to_lif > 0.2)]      # far below: the signal is not the tracer
    days = sorted(t.date.unique())
    if not days:
        return
    fig, ax = plt.subplots(figsize=(11, 6.3))
    colours = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
    ax.axhline(1.0, color=AXIS, linewidth=1.2)
    ax.text(1.02e-12, 1.02, "Tracer OH = LIF OH", fontsize=9.5, color=MUTED, va="bottom")
    for day, colour, marker in zip(days, colours, "osD^"):
        d = t[t.date == day].sort_values("k_oh")
        ax.plot(d.k_oh, d.ratio_to_lif, linestyle="none", marker=marker, markersize=9, color=colour,
                markeredgecolor=SURFACE, markeredgewidth=1.5, label=f"{_experiment(day)} · {pd.Timestamp(day):%d %B}", zorder=3)
    for name, d in t.groupby("tracer"):
        below = name in ("Isoprene", "Furan")       # neighbours on the k axis: one label above, one below
        ax.annotate(name, (d.k_oh.mean(), d.ratio_to_lif.min() if below else d.ratio_to_lif.max()),
                    xytext=(0, -17 if below else 9), textcoords="offset points", ha="center", fontsize=9.5, color=INK2)
    ax.set_xscale("log")
    ax.set_xlim(1e-12, 2e-10)
    ax.set_ylim(0, max(1.3, float(t.ratio_to_lif.max()) * 1.12))
    ax.set_xlabel("OH rate constant of the tracer (cm³ s⁻¹)")
    ax.set_ylabel("OH from the tracer decay / OH from LIF")
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.legend(frameon=False, loc="upper right")
    _frame(ax)
    fig.suptitle("Tracer OH relative to LIF OH", x=0.012, ha="left", fontsize=15, fontweight="bold", color=INK)
    fig.text(0.012, 0.012, "Slope of the tracer OH exposure against the integral of the LIF OH, each over the time the tracer could be followed. "
             "Dilution from the chamber flow.", fontsize=9.5, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 0.93))
    _save(fig, "oh_from_decays_ratio_to_lif.png")


MEAN = "#b3261e"
ACN = "#0b6e6e"
GREY = {"Benzene": "#8a8f98"}


def fig_average(mean: pd.DataFrame, each: pd.DataFrame) -> None:
    """The weighted mean OH with its uncertainty, every tracer behind it, and the LIF OH; one panel per day."""
    acn = mean[mean.dilution_from == "acetonitrile"]
    mean, each = mean[mean.dilution_from == "flow"], each[each.dilution_from == "flow"]
    days = sorted(mean.date.unique())
    if not days:
        return
    ncol = 3
    nrow = int(np.ceil(len(days) / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(16, 4.3 * nrow + 1.3), sharey=True, squeeze=False)
    top = 0.0
    for ax, day in zip(axes.flat, days):
        m = mean[mean.date == day].set_index("time_utc")
        for name, g in each[each.date == day].groupby("tracer", sort=False):
            g = g[g.time_utc.isin(m.index)]
            ax.plot(g.time_utc, g.oh / 1e6, linestyle="none", marker=MARKERS.get(name, "o"), markersize=4.5, alpha=0.75,
                    color={**COLOURS, **GREY}[name], markeredgecolor=SURFACE, markeredgewidth=0.5, label=name, zorder=2)
        # a gap in the series (between two sunlit periods) breaks the line
        parts = (m.index.to_series().diff() > pd.Timedelta(minutes=45)).cumsum()
        for k, (_, p) in enumerate(m.groupby(parts.to_numpy())):
            ax.fill_between(p.index, (p.oh - p.u_total) / 1e6, (p.oh + p.u_total) / 1e6, color=MEAN, alpha=0.16, linewidth=0,
                            label="± uncertainty of the mean" if k == 0 else None, zorder=1)
            ax.plot(p.index, p.oh / 1e6, color=MEAN, linewidth=2.6, label="Mean, dilution from the chamber flow" if k == 0 else None, zorder=4)
        a = acn[acn.date == day].set_index("time_utc")
        for k, (_, p) in enumerate(a.groupby((a.index.to_series().diff() > pd.Timedelta(minutes=45)).cumsum().to_numpy())):
            ax.plot(p.index, p.oh / 1e6, color=ACN, linewidth=2.2, linestyle=(0, (4, 2)),
                    label="Mean, dilution from acetonitrile" if k == 0 else None, zorder=4)
        c = od.chamber(day)
        lif = c["OH_LIF"].rolling(od.WINDOW_MIN, center=True, min_periods=od.WINDOW_MIN // 2).mean()[m.index[0]:m.index[-1]] / 1e6
        if lif.notna().any():
            ax.plot(lif.index, lif, color=INK, linewidth=2.2, label="LIF (measured)", zorder=5)
            top = max(top, float(lif.max()))
        top = max(top, float(((m.oh + m.u_total) / 1e6).max()))
        ax.set_title(f"{_experiment(day)} · {pd.Timestamp(day):%d %B}")
        ax.axhline(0, color=AXIS, linewidth=1)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        ax.xaxis.set_major_locator(mdates.HourLocator(interval=2))
        _frame(ax)
    for ax in axes.flat[len(days):]:
        ax.set_visible(False)
    for row in axes:
        row[0].set_ylabel("OH (10⁶ cm⁻³)")
    for ax in axes[-1]:
        ax.set_xlabel("Time (UTC)")
    axes[0, 0].set_ylim(-1.0, np.ceil(min(top, 25.0) * 1.08))
    handles = {}
    for ax in axes.flat:
        for h, lab in zip(*ax.get_legend_handles_labels()):
            handles.setdefault(lab, h)
    order = [n for n in ["LIF (measured)", "Mean, dilution from the chamber flow", "± uncertainty of the mean", "Mean, dilution from acetonitrile", *COLOURS, *GREY] if n in handles]
    fig.legend([handles[n] for n in order], order, loc="upper left", bbox_to_anchor=(0.008, 0.955 if nrow > 1 else 0.9),
               ncol=6, frameon=False, fontsize=10.5, handlelength=1.8, columnspacing=1.4)
    fig.suptitle("OH from the decay of injected tracers: mean of all tracers", x=0.012, ha="left", fontsize=15, fontweight="bold", color=INK)
    fig.text(0.012, 0.012, f"Slope of the OH exposure in a {od.WINDOW_MIN} min moving window, weighted by 1 / variance. The band combines the scatter of the signal, "
             "the rate constants, the dilution and the disagreement between tracers (one standard deviation).\nPoints: single tracers with the dilution from the chamber flow.", fontsize=9.5, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 0.88 if nrow > 1 else 0.8))
    _save(fig, "oh_from_decays_average.png")


if __name__ == "__main__":
    fig_average(*od.write_series())
    days = od.days()
    table = pd.concat([od.summary(d) for d in days], ignore_index=True)
    OUTPUT_DIR.mkdir(exist_ok=True)
    table.to_csv(OUTPUT_DIR / "oh_from_decays.csv", index=False, float_format="%.4g")
    fig_timeseries(days)
    fig_timeseries(days, reference="Acetonitrile")
    fig_ratio(table)
