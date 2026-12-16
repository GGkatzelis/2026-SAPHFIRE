"""PNG figures of the injection check: OH reactivity, TOC, PTR and trace gases.

    python injection_adjustment_figures.py            # writes output/figures/*.png and the CSVs
    python injection_adjustment_figures.py --ptr-dir "<folder with other PTR files>"

    1  adjustment factors per mixture from OH reactivity and TOC, every experiment
    2  organic carbon per experiment: logged, kOH-adjusted, measured by TOC
    3  PTR against the logged and against the kOH-adjusted amounts, per formula (violins)
    4  PTR against expected, mean per formula, logged and adjusted
    5  CO, NO and NO2 from the bottles: measured against logged
    6  the HONO bubbler: HONO, NO and NO2 it added, per period
    7  NO, NO2 and HONO through the bubbler periods (time series)
    8  measured starting conditions of every experiment (table)

With --ptr-dir the PTR figures (3, 4) are written a second time with the suffix "_new_ptr".
"""
from __future__ import annotations

import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                                   # noqa: E402
import numpy as np                                                # noqa: E402
import pandas as pd                                               # noqa: E402

import injection_adjustment as ia                                 # noqa: E402
import ptr_vs_injections as pvi                                   # noqa: E402
import ptr_vs_injections_figures as pf                            # noqa: E402
from injections import OUTPUT_DIR, injection_log                  # noqa: E402
from ptr_vs_injections_figures import AXIS, BLUE, GRID, INK, INK2, MUTED, ORANGE, _frame   # noqa: E402

AQUA = "#1baf7a"
SURFACE = "#fcfcfb"
FIG_DIR = OUTPUT_DIR / "figures"
EXPERIMENTS = ["E01", "E02", "E03", "E04", "E05", "E06", "E07", "E08", "E09", "E10", "E11", "E12"]

plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 11, "axes.titlesize": 12,
                     "axes.titleweight": "bold", "axes.titlelocation": "left", "figure.facecolor": SURFACE,
                     "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE, "axes.labelcolor": INK2,
                     "text.color": INK})


SLIDES = False          # --slides: no titles or footnotes in the image (the slide carries them), larger text


def _subplots(*a, figsize, **k):
    if SLIDES:
        figsize = (figsize[0] * 0.82, figsize[1] * 0.82)
    return plt.subplots(*a, figsize=figsize, **k)


def _note(fig, text: str, **kw) -> None:
    if not SLIDES:
        fig.text(0.012, 0.012, text, **kw)


def _save(fig, name: str, title: str, sub: str = "") -> None:
    if SLIDES:
        (FIG_DIR / "slides").mkdir(parents=True, exist_ok=True)
        fig.savefig(FIG_DIR / "slides" / name, dpi=200)
        plt.close(fig)
        return
    fig.suptitle(title, x=0.012, ha="left", fontsize=15, fontweight="bold", color=INK)
    if sub:
        fig.text(0.012, 0.925 if fig.get_figheight() > 6 else 0.905, sub, ha="left", va="top", fontsize=10.5, color=INK2)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG_DIR / name, dpi=170)
    plt.close(fig)
    print("written", FIG_DIR / name)


def _day_label(exp: str, date: str, both_days: set) -> str:
    return f"{exp}\n{pd.Timestamp(date):%d %b}" if exp in both_days else exp


# ---------------------------------------------------------------- 1 factors per mixture
def fig_factors(koh: pd.DataFrame, toc: pd.DataFrame) -> None:
    mixes = ["Mix B", "Mix A", "Mix C"]
    names = {"Mix B": "Mix B · hydrocarbons", "Mix A": "Mix A · phenols and furans", "Mix C": "Mix C · carbonyls"}
    keys = sorted({(r.experiment, r.date) for t in (koh, toc) for r in t[t.injection.isin(mixes)].itertuples()},
                  key=lambda k: k[1])
    twice = {e for e in {k[0] for k in keys} if sum(k[0] == e for k in keys) > 1}
    pos = {k: i for i, k in enumerate(keys)}
    fig, axes = _subplots(1, 3, figsize=(15, 6.2), sharey=True)
    mean = ia.mean_factors(koh)
    for ax, mix in zip(axes, mixes):
        ax.axhline(1.0, color=AXIS, linewidth=1.0, zorder=1)
        for t, colour, marker, dx, label in ((koh, BLUE, "o", -0.14, "OH reactivity (LP-LIF)"),
                                             (toc, ORANGE, "s", 0.14, "Organic carbon (TOC)")):
            d = t[(t.injection == mix) & t.factor.notna()]
            if "date" in d and label.startswith("Organic"):
                d = d[~d.date.isin(ia.EXCLUDE_TOC)]
            x = np.array([pos[(r.experiment, r.date)] for r in d.itertuples()]) + dx
            ok = d.usable.to_numpy()
            ax.errorbar(x, d.factor, yerr=d.factor_unc, fmt="none", ecolor=colour, elinewidth=1.2, alpha=0.55, zorder=2)
            ax.scatter(x[ok], d.factor[ok], s=62, marker=marker, color=colour, edgecolors="white", linewidths=1.2,
                       zorder=3, label=label)
            ax.scatter(x[~ok], d.factor[~ok], s=62, marker=marker, facecolors=SURFACE, edgecolors=colour,
                       linewidths=1.4, zorder=3)
            for xi, r in zip(x, d.itertuples()):
                ax.annotate(f"{r.factor:.2f}", (xi, r.factor), xytext=(0, 9 if colour == BLUE else -15),
                            textcoords="offset points", ha="center", fontsize=9, color=INK2)
        if mix in mean.index:
            ax.text(0.02, 0.04, f"OH reactivity, mean of {int((koh[koh.usable].injection == mix).sum())} experiments: "
                                f"{mean[mix]:.2f}", transform=ax.transAxes, fontsize=10, color=INK2)
        ax.set_title(names[mix])
        ax.set_xticks(range(len(keys)), [_day_label(e, d, twice) for e, d in keys], fontsize=9.5)
        ax.set_xlim(-0.6, len(keys) - 0.4)
        ax.set_ylim(0, 1.6)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        _frame(ax)
    axes[0].set_ylabel("measured step / step expected from the logbook")
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper right", bbox_to_anchor=(0.995, 0.935), ncol=2, frameon=False, fontsize=10.5)
    _note(fig,
             "Step = plateau before the next injection minus the plateau before this one, dark chamber. Open markers: "
             "step not clear of the scatter. OH reactivity is archived for E01 to E05 only.\n"
             "TOC responds slowly to mix A: where mix C follows 15 min later (E02, E03, E11) part of the mix A carbon "
             "appears in the mix C step. Mix D, propene and ethene are too small for single steps.",
             fontsize=9.5, color=INK2, va="bottom")
    fig.tight_layout(rect=(0, 0.085, 1, 0.9))
    _save(fig, "1_adjustment_factors_koh_toc.png",
          "The mixtures give about 80 % of the logged OH reactivity (0.54 to 0.91); TOC sees less of mix A",
          "Measured against expected step of every mixture injection, all experiments")


# ---------------------------------------------------------------- 2 carbon totals
def fig_carbon(tot: pd.DataFrame) -> None:
    tot = tot.dropna(subset=["toc_measured"]).reset_index(drop=True)
    twice = {e for e in tot.experiment if (tot.experiment == e).sum() > 1}
    x = np.arange(len(tot))
    fig, ax = _subplots(figsize=(13, 6.2))
    w = 0.26
    series = (("logged", "Logged (logbook amounts)", MUTED), ("koh_adjusted", "Adjusted to the OH reactivity", BLUE),
              ("toc_measured", "Measured by TOC", ORANGE))
    for i, (col, label, colour) in enumerate(series):
        xs = x + (i - 1) * (w + 0.02)
        bars = ax.bar(xs, tot[col], width=w, color=colour, label=label, zorder=3)
        if col == "koh_adjusted":                     # mean factors, not this experiment's own: lighter
            for b, own in zip(bars, tot.own_factors):
                if not own:
                    b.set_alpha(0.45)
        for xi, v in zip(xs, tot[col]):
            ax.annotate(f"{v:.0f}", (xi, v), xytext=(0, 3), textcoords="offset points", ha="center", fontsize=9, color=INK2)
    for xi, r in zip(x, tot.itertuples()):
        ax.annotate(f"{r.toc_measured / r.logged:.2f} × logged\n{r.toc_measured / r.koh_adjusted:.2f} × adjusted",
                    (xi, 0), xytext=(0, -34), textcoords="offset points", ha="center", va="top", fontsize=9, color=INK2,
                    annotation_clip=False)
    ax.set_xticks(x, [_day_label(e, d, twice).replace("\n", " · ") for e, d in zip(tot.experiment, tot.date)])
    ax.set_ylabel("organic carbon added before the light or oxidant (ppbC)")
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.legend(loc="upper left", frameon=False, ncol=3, fontsize=10.5)
    ax.set_ylim(0, tot[["logged", "koh_adjusted", "toc_measured"]].max().max() * 1.15)
    _frame(ax)
    _note(fig,
             "Adjusted: mixes A, B and C times their OH-reactivity factor; solid blue where the factor was measured in that "
             "experiment (E02, E03), light blue where the mean of E01 to E03 is used (B 0.82, A 0.84, C 0.69).\n"
             "Mix D, propene and ethene are not adjusted. CO is not part of the TOC signal. E01 and E09 have no TOC data; "
             "9 July is left out (TOC baseline shift at the first injection).\n"
             "E05 is the two ketones only and E10 is mix A only: TOC sees little of the ketones (0.3) and of mix A (0.6).",
             fontsize=9.5, color=INK2, va="bottom")
    fig.tight_layout(rect=(0, 0.17, 1, 0.9))
    _save(fig, "2_organic_carbon_per_experiment.png",
          "Full surrogate: TOC finds 70 to 80 % of the logged carbon, 83 to 97 % of the kOH-adjusted carbon",
          "Organic carbon in the dark chamber per experiment: logbook, adjusted to OH reactivity, and measured")


# ---------------------------------------------------------------- 3, 4 PTR
def _ptr_compare(f: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    log = injection_log()
    return pvi.compare(log), pvi.compare(ia.adjusted_log(f, log))


def fig_ptr(f: dict, suffix: str = "", which: str = "archived PTR files") -> None:
    raw, adj = _ptr_compare(f)
    order = list(pvi.formula_summary(raw.dropna(subset=["pct_difference"])).formula)   # by the logged median
    fig, axes = _subplots(1, 2, figsize=(16, 11), sharey=True)
    for ax, d, title in ((axes[0], raw, "Against the logged amounts"),
                         (axes[1], adj, "Against the amounts adjusted to the OH reactivity")):
        pf.pct_by_formula(ax, d, kind="Violin", order=order)
        ax.set_title(title, pad=26)
        ax.set_xlim(-110, 200)
        med = d.pct_difference.median()
        within = (d.pct_difference.abs() <= pf.TOLERANCE).mean() * 100
        ax.text(0.99, 0.015, f"median of all {med:+.0f} %\nwithin ± {pf.TOLERANCE:.0f} %: {within:.0f} % of the points",
                transform=ax.transAxes, ha="right", va="bottom", fontsize=10, color=INK2)
    axes[1].tick_params(axis="y", labelleft=False)
    _note(fig,
             f"PTR-ToF-MS increase over its background, 10 min before the roof opened or the oxidant went in ({which}). "
             "One point per experiment.\nAdjusted: mixes A, B and C times their OH-reactivity factor (own step in E01 to E03, "
             "their mean elsewhere); neat liquids, mix D, propene and ethene as logged.",
             fontsize=9.5, color=INK2, va="bottom")
    fig.tight_layout(rect=(0, 0.045, 1, 0.94))
    m_raw, m_adj = raw.pct_difference.median(), adj.pct_difference.median()
    _save(fig, f"3_ptr_vs_expected_violins{suffix}.png",
          f"PTR per formula: median {m_raw:+.0f} % against the logged amounts, {m_adj:+.0f} % against the kOH-adjusted amounts")

    fig, axes = _subplots(1, 2, figsize=(15, 7.4))
    for ax, d, title in ((axes[0], raw, "Against the logged amounts"),
                         (axes[1], adj, "Against the amounts adjusted to the OH reactivity")):
        pf.observed_vs_expected(ax, d, mode="Mean per formula", log_axes=True, labels="Outliers")
        ax.set_title(title)
        ax.set_aspect("equal")
    _note(fig, f"Mean over the experiments per formula; bars: standard deviation between experiments "
                           f"({which}). Labelled: more than 50 % away.", fontsize=9.5, color=INK2, va="bottom")
    fig.tight_layout(rect=(0, 0.04, 1, 0.93))
    _save(fig, f"4_ptr_observed_vs_expected{suffix}.png",
          "PTR increase against the expected mixing ratio, mean per formula")
    raw.assign(expected="logged").to_csv(OUTPUT_DIR / f"ptr_vs_expected{suffix}.csv", index=False)
    adj.assign(expected="koh_adjusted").to_csv(OUTPUT_DIR / f"ptr_vs_expected_koh_adjusted{suffix}.csv", index=False)


# ---------------------------------------------------------------- 5 bottles
def fig_bottles(g: pd.DataFrame) -> None:
    b = g[g.kind.str.endswith("bottle") & g.ratio.notna()].copy()
    b["gas"] = b.kind.str.replace(" bottle", "")
    b["clean"] = ~b.roof_open & ~(b.o3_ppbv > 5)
    fig, axes = _subplots(1, 3, figsize=(14.5, 6), sharey=True, width_ratios=[4, 4, 8])
    for ax, gas in zip(axes, ("CO", "NO", "NO2")):
        d = b[b.gas == gas].reset_index(drop=True)
        x = np.arange(len(d))
        ax.axhline(1.0, color=AXIS, linewidth=1.0, zorder=1)
        ok = d.clean.to_numpy()
        ax.scatter(x[ok], d.ratio[ok], s=70, color=BLUE, edgecolors="white", linewidths=1.2, zorder=3,
                   label="dark chamber, no ozone")
        ax.scatter(x[~ok], d.ratio[~ok], s=70, facecolors=SURFACE, edgecolors=BLUE, linewidths=1.4, zorder=3,
                   label="ozone present or roof open")
        for xi, r in zip(x, d.itertuples()):
            ax.annotate(f"{r.ratio:.2f}", (xi, r.ratio), xytext=(0, 9), textcoords="offset points", ha="center",
                        fontsize=9.5, color=INK2)
            n = 0 if r.logged_ppbv >= 100 else 1
            ax.annotate(f"{r.logged_ppbv:.{n}f} →\n{r.measured_ppbv:.{n}f} ppb", (xi, 0.06), ha="center", va="bottom",
                        fontsize=8.5, color=MUTED)
        m = d.ratio[ok].mean()
        ax.set_title(f"{gas} · mean {m:.2f}" + ("" if ok.all() else " (filled)"))
        ax.set_xticks(x, [f"{r.experiment}\n{pd.Timestamp(r.date):%d %b}\n{r.time_utc}" for r in d.itertuples()], fontsize=9)
        ax.set_xlim(-0.6, len(d) - 0.4)
        ax.set_ylim(0, 1.3)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        _frame(ax)
    axes[0].set_ylabel("measured step / logged amount")
    h, lab = axes[2].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper right", bbox_to_anchor=(0.995, 0.935), ncol=2, frameon=False, fontsize=10.5)
    _note(fig,
             "Measured: MIRO (CO) and CLD (NO + NO2 as NOx), mean of 5 min before against 5 min after mixing. Logged: "
             "bottle mixing ratio × MFC flow × time into 270 m³.\nGrey numbers: logged → measured. With ozone in the "
             "chamber part of the NOx reacts on within minutes, so those points are lower limits.",
             fontsize=9.5, color=INK2, va="bottom")
    fig.tight_layout(rect=(0, 0.085, 1, 0.9))
    _save(fig, "5_bottle_injections_co_no_no2.png",
          "CO, NO and NO2 from the bottles arrive at about 75 to 85 % of the logged amount",
          "Use the measured values as model input, not the logbook amounts")


# ---------------------------------------------------------------- 6 bubbler bars
def fig_bubbler(g: pd.DataFrame) -> None:
    h = g[g.kind == "HONO bubbler"].reset_index(drop=True)
    x = np.arange(len(h))
    fig, ax = _subplots(figsize=(12.5, 6.2))
    bottom = np.zeros(len(h))
    for col, colour, label in (("HONO", AQUA, "HONO (ICAD)"), ("NO", BLUE, "NO (CLD)"), ("NO2", ORANGE, "NO2 (CLD)")):
        v = h[col].clip(lower=0).to_numpy()
        ax.bar(x, v, bottom=bottom, width=0.62, color=colour, edgecolor=SURFACE, linewidth=2, label=label, zorder=3)
        for xi, vi, bi in zip(x, v, bottom):
            if vi > 1.2:
                ax.text(xi, bi + vi / 2, f"{vi:.1f}", ha="center", va="center", fontsize=10,
                        color="white", fontweight="bold", zorder=4)
        bottom += v
    for xi, r, top in zip(x, h.itertuples(), bottom):
        nox = r.NO + r.NO2
        ax.annotate(f"NOx {nox:.0f} ppb\nHONO / NOx {r.HONO / nox:.2f}", (xi, top), xytext=(0, 5),
                    textcoords="offset points", ha="center", fontsize=9.5, color=INK2)
    mins = [(pd.Timestamp(f"{r.date} {r.end_utc}") - pd.Timestamp(f"{r.date} {r.time_utc}")).seconds // 60 for r in h.itertuples()]
    ax.set_xticks(x, [f"{r.experiment} · {pd.Timestamp(r.date):%d %b}\n{r.time_utc}–{r.end_utc}\n{m} min"
                      for r, m in zip(h.itertuples(), mins)], fontsize=9.5)
    ax.set_ylabel("added during the bubbler period (ppbv)")
    ax.set_ylim(0, bottom.max() * 1.22)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.legend(loc="upper left", frameon=False, ncol=3, fontsize=10.5)
    _frame(ax)
    _note(fig,
             "Step from 5 min before the bubbler period to 5 min after it. On 10 July the chamber still held ozone from the "
             "day before, so the NO arrived as NO2.\nNone of this NOx is in the logbook amounts: a model that adds only "
             "HONO starts with far too little NOx.", fontsize=9.5, color=INK2, va="bottom")
    fig.tight_layout(rect=(0, 0.085, 1, 0.9))
    _save(fig, "6_hono_bubbler_adds_nox.png",
          "Every HONO addition also added 21 to 29 ppb of NOx: about 8 times the HONO",
          "What each HONO bubbler period put into the chamber, from the measurements")


# ---------------------------------------------------------------- 7 bubbler time series
def fig_bubbler_series(g: pd.DataFrame) -> None:
    h = g[g.kind == "HONO bubbler"]
    days = list(dict.fromkeys(zip(h.experiment, h.date)))
    fig, axes = _subplots(2, 2, figsize=(14.5, 8.6))
    hours = lambda idx, day: (idx - pd.Timestamp(day)).total_seconds() / 3600.0          # noqa: E731
    for ax, (exp, day) in zip(axes.flat, days):
        p = h[h.date == day]
        t0 = pd.Timestamp(f"{day} {p.time_utc.min()}") - pd.Timedelta(minutes=30)
        t1 = pd.Timestamp(f"{day} {p.end_utc.max()}") + pd.Timedelta(minutes=45)
        for name, colour in (("NO", BLUE), ("NO2", ORANGE), ("HONO", AQUA)):
            s = ia.series(day, name)
            s = s[(s.index >= t0) & (s.index <= t1)]
            ax.plot(hours(s.index, day), s.to_numpy(), color=colour, linewidth=2.0, label=name, zorder=3)
            if len(s):
                ax.annotate(f"{name} {s.iloc[-1]:.1f}", (hours(s.index, day)[-1], s.iloc[-1]), xytext=(5, 0),
                            textcoords="offset points", va="center", fontsize=9.5, color=INK2, annotation_clip=False)
        for r in p.itertuples():
            a, b = (hours(pd.DatetimeIndex([pd.Timestamp(f"{day} {x}")]), day)[0] for x in (r.time_utc, r.end_utc))
            ax.axvspan(a, b, color=MUTED, alpha=0.14, linewidth=0, zorder=0)
            ax.text((a + b) / 2, 1.01, "bubbler", transform=ax.get_xaxis_transform(), ha="center", va="bottom",
                    fontsize=9, color=MUTED)
        for r in g[(g.date == day) & g.kind.isin(["NO bottle", "NO2 bottle"])].itertuples():
            tt = hours(pd.DatetimeIndex([pd.Timestamp(f"{day} {r.time_utc}")]), day)[0]
            if hours(pd.DatetimeIndex([t0]), day)[0] <= tt <= hours(pd.DatetimeIndex([t1]), day)[0]:
                ax.axvline(tt, color=INK2, linewidth=1.0, zorder=1)
                ax.text(tt, 0.97, " " + r.kind, transform=ax.get_xaxis_transform(), va="top", fontsize=9, color=INK2)
        roof = ia.series(day, "roof")
        if roof is not None:
            r_ = roof[(roof.index >= t0) & (roof.index <= t1)]
            opened = r_[(r_ < 0.5) & (r_.shift(1) >= 0.5)]         # closed -> open (roof_all: 1 closed)
            if len(opened):
                tt = hours(opened.index, day)[0]
                ax.axvline(tt, color=INK2, linewidth=1.0, linestyle="dashed", zorder=1)
                ax.text(tt, 0.87, " roof opens", transform=ax.get_xaxis_transform(), va="top", fontsize=9, color=INK2)
        ax.set_title(f"{exp} · {pd.Timestamp(day):%d %B}", pad=16)
        ax.xaxis.set_major_formatter(plt.FuncFormatter(pf._clock))
        ax.xaxis.set_major_locator(plt.MultipleLocator(0.5))
        ax.set_ylim(bottom=min(0, ax.get_ylim()[0]))
        ax.set_ylabel("ppbv")
        ax.grid(color=GRID, linewidth=0.8)
        _frame(ax)
    for ax in axes[1]:
        ax.set_xlabel("time of day (UTC)")
    h_, lab = axes.flat[0].get_legend_handles_labels()
    fig.legend(h_, lab, loc="upper right", bbox_to_anchor=(0.995, 0.955), ncol=3, frameon=False, fontsize=10.5)
    fig.tight_layout(rect=(0, 0.0, 0.985, 0.9))
    _save(fig, "7_hono_bubbler_time_series.png",
          "NO and NO2 rise together with HONO whenever the bubbler runs",
          "CLD (NO, NO2) and ICAD (HONO), one-minute data; shaded: logged bubbler periods")


# ---------------------------------------------------------------- 8 table of starting conditions
def fig_start_table(c: pd.DataFrame, g: pd.DataFrame) -> None:
    logged = g[g.kind.isin(["NO bottle", "NO2 bottle"])]
    logged_co = g[g.kind == "CO bottle"]
    rows = []
    for r in c.itertuples():
        before = lambda d: d[(d.date == r.date) & (d.time_utc < r.until_utc)].logged_ppbv.sum()      # noqa: E731
        fmt = lambda v, n=1: "–" if pd.isna(v) else f"{max(v, 0):.{n}f}"                               # noqa: E731
        lnox, lco = before(logged), before(logged_co)
        rows.append([r.experiment, f"{pd.Timestamp(r.date):%d %b}", r.until_utc, fmt(r.NO), fmt(r.NO2), fmt(r.HONO),
                     fmt(r.NO + r.NO2), fmt(lnox) if lnox else "none", fmt(r.CO, 0), fmt(lco, 0) if lco else "none",
                     fmt(r.kOH), fmt(r.TOC, 0)])
    cols = ["Exp.", "Date", "Dark until\n(UTC)", "NO", "NO2", "HONO", "NOx\nmeasured", "NOx\nlogged", "CO\nmeasured",
            "CO\nlogged", "kOH\n(s⁻¹)", "TOC\n(ppbC)"]
    fig, ax = _subplots(figsize=(13.5, 6.0))
    ax.set_position((0.02, 0.0, 0.96, 1.0))
    ax.axis("off")
    tb = ax.table(cellText=rows, colLabels=cols, loc="center", cellLoc="center", bbox=(0, 0.11, 1, 0.74))
    tb.auto_set_font_size(False)
    tb.set_fontsize(11)
    for (i, j), cell in tb.get_celld().items():
        cell.set_edgecolor(GRID)
        cell.set_linewidth(0.8)
        cell.set_facecolor("#f0efec" if i == 0 else SURFACE)
        cell.get_text().set_color(INK if i == 0 or j in (6, 8) else INK2)
        if i == 0:
            cell.set_height(cell.get_height() * 1.6)
            cell.get_text().set_fontweight("bold")
        elif j in (6, 8):
            cell.get_text().set_fontweight("bold")
    _note(fig,
             "Mean of the 10 min before the roof opened or the first oxidant went in; mixing ratios in ppbv. "
             "Logged: sum of the bottle injections up to then (the bubbler has no logged amount).\n"
             "CLD (NO, NO2), ICAD (HONO), MIRO (CO), LP-LIF (kOH), TOC. On 9 and 10 July CO is left from the days before. "
             "– : no data in the archive.", fontsize=9.5, color=INK2, va="bottom")
    _save(fig, "8_measured_start_conditions.png",
          "Measured starting conditions per experiment: use these as model input",
          "NOx reaches 36 to 52 ppb on the HONO days, where the logbook gives 11 or none; CO is about three quarters of the logged amount")


def main() -> None:
    args = sys.argv[1:]
    if "--slides" in args:
        global SLIDES, SURFACE
        SLIDES, SURFACE = True, "#ffffff"
        plt.rcParams.update({"figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE})
    ptr_dir = args[args.index("--ptr-dir") + 1] if "--ptr-dir" in args else None
    OUTPUT_DIR.mkdir(exist_ok=True)
    inj = ia.dark_injections()
    koh, toc = ia.steps("koh", inj), ia.steps("toc", inj)
    for name, t in (("koh", koh), ("toc", toc)):
        t.drop(columns=["members"]).to_csv(OUTPUT_DIR / f"steps_{name}.csv", index=False, float_format="%.4g")
    f, ftab = ia.factors_everywhere(koh, inj)
    ftab.to_csv(OUTPUT_DIR / "koh_adjustment_factors.csv", index=False, float_format="%.3f")
    tot = ia.carbon_totals(koh, inj)
    tot.to_csv(OUTPUT_DIR / "organic_carbon_totals.csv", index=False, float_format="%.4g")
    gas = ia.gas_steps()
    gas.to_csv(OUTPUT_DIR / "steps_trace_gases.csv", index=False, float_format="%.4g")
    start = ia.start_conditions()
    start.to_csv(OUTPUT_DIR / "start_conditions.csv", index=False, float_format="%.4g")

    fig_factors(koh, toc)
    fig_carbon(tot)
    fig_ptr(f)
    fig_bottles(gas)
    fig_bubbler(gas)
    fig_bubbler_series(gas)
    fig_start_table(start, gas)
    if ptr_dir:
        os.environ["SAPHFIRE_PTR_DIR"] = ptr_dir
        pvi.load_ptr.cache_clear()
        fig_ptr(f, "_new_ptr", "new PTR files, not yet archived")
    print(tot.round(2).to_string(index=False))
    print(ia.mean_factors(koh).round(3).to_string())


if __name__ == "__main__":
    main()
