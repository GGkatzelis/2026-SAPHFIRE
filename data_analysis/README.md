# Data analysis

Analysis of the SAPHFIRE 2026 data in the sciebo archive. Three analyses:

1. **PTR-ToF-MS vs injections:** do the instruments see what was injected?
2. **Injection adjustment:** what went into the chamber, judged by OH reactivity, TOC and the
   trace-gas instruments.
3. **OH from tracer decays:** OH from the decay of the injected compounds, compared with LIF.

All three read the archived files and write tables to `output/` and figures to
`output/figures/` (both git-ignored).

## PTR-ToF-MS vs injections

Compares the expected mixing ratio of every logged injection with the increase the
PTR-ToF-MS measured before the roof opened.

```
run_ptr_vs_injections.bat          # desktop window (PyQt), no browser, no console
python ptr_vs_injections.py        # summary in the terminal, CSVs in output/
python injections.py               # the injection log with expected ppbv, CSV in output/
```

| File | What it does |
|---|---|
| `logged_injections.csv` | Every injection in the logbook: time (UTC), what, how much. **Not in git** (see below). Edit here to correct an amount or a time. |
| `injections.py` | Turns each logged injection into expected ppbv per compound, using the planner in `../injection_preparation` (solution compositions, chamber volume, bottles, MFC corrections). |
| `ptr_vs_injections.py` | The comparison: expected, PTR background, PTR average, % difference and the pattern at injection, per experiment and PTR formula. The averaging windows are in `WINDOWS`. |
| `ptr_vs_injections_figures.py` | The matplotlib figures (no Qt), each drawn into a given Axes. |
| `ptr_vs_injections_gui.py` | The desktop window (PyQt6). Look, loading box and mouse interaction come from `../saphfire_gui`, the JUICE format. |

### Method

- **Expected** is the increase at injection: 270 m3 chamber at 298.15 K and 1013.25 hPa,
  no dilution, wall loss or chemistry. MFC flows use 0 degC as the standard temperature.
- **Formulas, not compounds.** PTR cannot separate isomers, so injected compounds with the
  same formula are summed and compared with the one PTR signal (for example the three C8
  aromatics at C8H10).
- **Averaging window:** the 10 min before the roof opened (length adjustable in the GUI).
  Night experiments use the 10 min before the first oxidant; injections with no later roof
  opening use the minutes up to 20 min after the injection. An injection inside the window
  shortens it to the minutes after that injection.
- **Background:** PTR mean over the 10 min before the first injection of the formula. If
  the PTR was not running then, the background is taken as 0 and the row says so.
- **% difference** = (PTR average - background - expected) / expected x 100.
- **Pattern:** compares the mean 3 to 13 min after an injection with the 10 min before.
  "Increase at injection" needs a step above 5 x noise and above 20 % of the expected
  amount; "Slow increase" misses the step but reaches it by the averaging window.
- **Not corrected:** PTR fragmentation and interferences between formulas (for example
  1,8-cineole also appears at C10H16), and reactive loss before the window.
- Not measured by the PTR: ethene, CO, NO, NO2, HONO, O3 and the seed.

### GUI

An offline desktop window in the format of the JUICE results viewer: filters on the
left (experiments, how the compound was injected, averaging length, only clear
increases) apply to every tab; each tab has one row of options above its plot.

- **% difference by formula:** one row per formula, every experiment as a point, as
  violin, box or points only; one experiment can be highlighted.
- **Observed vs expected:** mean per formula with error bars (standard deviation or
  min-max between experiments), or every experiment as its own point; log or linear axes.
- **Time series:** the PTR signal of one formula around its injections, with the
  background and averaging windows and the expected level.
- **Table:** the numbers behind the plots; click a header to sort, Export CSV to save.

Mouse on every plot, as in JUICE: wheel zooms horizontally, Ctrl+wheel or right-drag
up/down zooms vertically, left-drag pans, double-click resets, right-click opens the
zoom / log scale menu. Hovering a point shows its values; clicking a point opens its
time series. "Save image" writes PNG, SVG or PDF.

## Injection adjustment

```
python injection_adjustment.py            # tables in the terminal, CSVs in output/
python injection_adjustment_figures.py    # figures 1 to 8 in output/figures/
```

For every injection into the dark chamber, the logged amount gives an expected step in OH
reactivity (ppbv x k_OH) and in organic carbon (ppbv x carbon atoms). The measured step is the
plateau before the next injection minus the plateau before this one, from LP-LIF kOH and TOC.
Measured / expected is the factor that brings the logged amount to the measurement. CO, NO and
NO2 from the bottles and the HONO bubbler are checked against MIRO, CLD and ICAD.

## Rate constants

`rate_constants.csv` holds the 298 K rate constants of every injected compound with OH, O3 and
NO3, with uncertainty, source and link (literature check of 15 December 2026: IUPAC datasheets
first, then Calvert et al. 2015 through the McGillen et al. database, then single studies). The
planner in `../injection_preparation` carries the same OH values since that date; the column
`k_oh_planner` keeps what the planner had before.

## OH from tracer decays

```
python oh_from_decays.py            # tables in the terminal, CSVs in output/
python oh_from_decays_figures.py    # figures oh_from_decays_*.png
```

A compound lost only to OH and dilution gives OH from its relative decay, so the PTR signal
needs no calibration, only k_OH.

- **Tracers:** toluene, C8 aromatics, propene, furan, isoprene, monoterpenes and
  2,5-dimethylfuran; benzene with a low weight. Isomers on one mass are treated as the
  injected mixture.
- **Corrections:** dilution from the chamber flow or from acetonitrile as reference (it does not
  react), and the O3 reaction with the measured O3. NO3 is not measured; an upper limit from
  the steady state is reported as a one-sided term.
- **Rules:** a tracer is followed down to 25 % of its start signal, and only on a day it was
  injected before the roof opened.
- **Output:** `oh_from_decays_average.csv` is the mean of the tracers per time, weighted by
  1 / variance, with the uncertainty split into signal scatter, rate constant, O3 correction,
  dilution and the disagreement between tracers. `oh_from_decays_tracers.csv` has every tracer;
  `oh_from_decays.csv` compares each tracer and method with LIF OH over whole periods.

### Data and privacy

The repository is public. `logged_injections.csv` (from the logbook) and `output/` are
git-ignored; on a new PC copy the CSV into this folder. The archived files are read from the
sciebo archive, found through `../Data submission evaluation/settings.py` (which needs
`settings_local.py`) or the environment variable `SAPHFIRE_ARCHIVE`.

The 2-decanone value is calculated here from its density (23.4 ppbv); the injections
workbook kept the draft value of 23.5 ppbv.
