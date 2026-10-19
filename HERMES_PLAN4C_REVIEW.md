# Hermes Plan 4C Code Review: `main.py`

**File reviewed:** `/home/john/CodingProjects/forward_variance/main.py` (168 LOC)
**Scope:** IndexBasedVariance, FuturesBasedVariance, plot_all
**Reviewer:** Hermes subagent (independent review — no prior review documents consulted)

---

## Summary

`main.py` is a single-file VIX term-structure analyzer that derives forward variance / volatility from two data sources (Cboe-published short-tenor VIX indices and a strip of VX futures) and renders a 4-panel comparison chart. The math is conceptually sound, but the implementation is brittle: it makes strong, unchecked assumptions about CSV schema, silently absorbs parsing failures via bare `except`, has at least one division-by-zero time bomb, leaks the matplotlib figure, and has zero tests or type annotations.

**Findings breakdown:**
- Critical: **4**
- High: **7**
- Medium: **9**
- Low: **6**
- Missing Infrastructure: **5**
- Numerical/Statistical (separate section): **6**

**Total: 37 findings**

---

## Critical

### C1. `main.py:30` — `IndexBasedVariance.__init__` — Unchecked `.values[0]` after mask can raise `IndexError`
**Why it's a problem:** `mask.any()` guards the `if`, but `df.loc[mask, 'Last']` can still be a length-0 or all-NaN series. The subsequent `.values[0]` only protects against the length-0 case; if the lone matching row has `Last == NaN` (after `clean_numeric`), `fwd_var = NaN`, `gap = NaN`, and `gap / (t2 - t1) = NaN` propagates silently into the entire result frame and downstream plots.
```python
if mask.any():
    val = df.loc[mask, 'Last'].values[0]
    data.append({'Days': days, 'Spot_Vol': val})
```
**Recommendation:** Validate `val` is finite (`np.isfinite(val)`) before appending. Raise a typed error (`MissingIndexError`) when a known index (e.g. `'VIX INDEX'`) is missing or non-numeric, since the whole calculation depends on it.

---

### C2. `main.py:67` — `FuturesBasedVariance.__init__` — Same `IndexError` risk for the spot anchor
**Why it's a problem:** `spot_mask` uses `na=False` but `df.loc[spot_mask, 'Last']` is not checked for emptiness, and `.values[0]` will raise `IndexError` if the spot VIX row is missing. The same path stores `np.nan` into `self.spot_vix` if `'Last'` is non-numeric, poisoning every interval.
```python
spot_mask = df['Financial Instrument'].str.contains('VIX INDEX', na=False)
self.spot_vix = df.loc[spot_mask, 'Last'].values[0]
```
**Recommendation:** Same as C1 — assert non-empty match and finite scalar; raise `MissingSpotAnchorError` with the column name when it fails.

---

### C3. `main.py:49` — `IndexBasedVariance._calculate` — Division by zero on duplicate `Days`
**Why it's a problem:** `fwd_var = gap / (t2 - t1)` divides by `t2 - t1`. If two rows in `day_map` map to the same `Days` (e.g. an upstream CSV that has both `'VIX'` and `'VIX INDEX'` containing the same horizon) the loop will divide by zero and emit `inf` / `nan`. The `.sort_values('Days')` does not de-duplicate. The result row silently gets `inf`, then `np.sqrt(max(0, inf)) = inf`, which renders as a flat line off the top of every plot.
```python
gap = total_var - (t1 * sig1**2)
fwd_var = gap / (t2 - t1)
```
**Recommendation:** De-duplicate with `self.raw_df = self.raw_df.drop_duplicates(subset='Days')` after sort, or guard with `if t2 == t1: continue` and warn.

---

### C4. `main.py:11` — `clean_numeric` — Bare `except:` swallows everything, including `KeyboardInterrupt`
**Why it's a problem:** `except:` (no exception class) catches **all** exceptions including `KeyboardInterrupt` and `SystemExit`. In CPython `except:` is technically `except BaseException:`. A user hitting Ctrl+C mid-cleanup will see no effect. It also masks real bugs (e.g. `TypeError` from a non-str/non-numeric column) into a silent `nan`.
```python
try:
    return float(val)
except:
    return np.nan
```
**Recommendation:** Use `except (ValueError, TypeError):` and log a warning with the original value. Add `sys.exit` is the right Ctrl+C behavior.

---

## High

### H1. `main.py:17`, `main.py:62` — `pd.read_csv` without schema validation
**Why it's a problem:** Both constructors assume (a) the file exists, (b) it has columns `'Last'`, `'Financial Instrument'`, (c) the index names appear as substrings. A missing file raises `FileNotFoundError`; a missing column raises `KeyError` deep inside `.apply(clean_numeric)`. There is no informative error.
```python
df = pd.read_csv(csv_path)
df['Last'] = df['Last'].apply(clean_numeric)
```
**Recommendation:** Validate up-front with a helper: `required = {'Last', 'Financial Instrument'}; missing = required - set(df.columns); raise ValueError(f"CSV missing columns: {missing}")`. Wrap the file open with a custom exception that includes the path.

---

### H2. `main.py:28`, `main.py:66` — `.str.contains(name, case=False, na=False)` substring match is unsafe
**Why it's a problem:** `'VIX'` is a substring of `'VIX INDEX'`, `'VIX1D'`, `'VIX3M'`, etc. Using `case=False` on a row that says only `"VIX 1 Day"` will not match `'VIX1D'`, but the mapping is fragile and order-dependent. The current map is hand-tuned; any new row like `'CBOE VIX1D Index'` will work, but `'VIX1D-FRONT-MONTH'` will silently be treated as the 1-day horizon — wrong.
```python
mask = df['Financial Instrument'].str.contains(name, case=False, na=False)
```
**Recommendation:** Use `regex=False` with exact match after a normalizer, or build an explicit alias table: `aliases = {'VIX1D': ['VIX1D', 'CBOE VIX1D'], ...}` and require exact equality with one of them.

---

### H3. `main.py:53` — `np.sqrt(max(0, fwd_var))` hides negative forward variance
**Why it's a problem:** Negative forward variance is mathematically impossible (variance is non-negative), but it can arise numerically from `gap` being slightly negative due to rounded input vols or ordering anomalies. Clamping via `max(0, fwd_var)` silently hides a model violation and produces a misleading `0.0` row instead of surfacing the issue.
```python
'Fwd_Vol': np.sqrt(max(0, fwd_var)),
```
**Recommendation:** Raise / log a warning when `fwd_var < 0`, and consider clipping with a tiny epsilon (e.g. `max(0, fwd_var)` is fine for output, but emit `logger.warning("Negative forward variance at interval %s: %g", i, fwd_var)`).

---

### H4. `main.py:116-120` — `plot_all.get_values` fallback hides data gaps
**Why it's a problem:** When `d` falls in a gap, the function silently returns `df.iloc[0][col]` — the first interval's value — across the whole "gap" range. The `where=(basis < 0)` fill_between on panel 4 then uses fabricated values, producing plots that look continuous but are nonsense in the gap region. There is also no fourth case for `d < df['Start_Day'].min()`.
```python
else:
    vals.append(df.iloc[0][col])
```
**Recommendation:** Return `np.nan` for unmatched grid points and let `np.interp` or `mask_invalid` handle them; or `raise` and force the caller to choose an explicit policy.

---

### H5. `main.py:163` — `plt.savefig` called without closing the figure
**Why it's a problem:** `plt.tight_layout()` and `plt.savefig(...)` are called, but `plt.close(fig)` is not. In non-interactive backends this is fine; in a long-running session (Jupyter, REPL, batch loop) the figure accumulates in the matplotlib registry and the process's memory grows linearly. There is also no DPI or bbox specification, so the saved PNG is at the default 100 dpi.
```python
plt.tight_layout()
plt.savefig('variance_analysis_report.png')
```
**Recommendation:** `plt.close(fig)` after save; pass `dpi=150, bbox_inches='tight'`.

---

### H6. `main.py:107` — `grid = np.linspace(1, max_days, max_days)` allocates a 365-element grid regardless of `max_days`
**Why it's a problem:** `max_days` is at most 365 for the 1Y tenor, but if data ever includes longer-dated futures the grid grows. The naming is confusing — it reads as if `np.linspace(1, max_days, max_days)` is a clever trick, but it's literally just `np.arange(1, max_days + 1)`. More importantly, the start at `1` (not `0`) means panel 1's `np.interp` evaluation at day 0 is off by one day.
```python
grid = np.linspace(1, max_days, max_days)
```
**Recommendation:** Use `grid = np.arange(0, max_days + 1)` (and document). Cap with `min(max_days, 750)` to defend against runaway memory.

---

### H7. `main.py:167-169` — Module-level execution — no `if __name__ == "__main__":` guard
**Why it's a problem:** Importing this module (e.g. for testing or for use as a library) immediately runs CSV reads and writes a PNG into the current working directory. There is no way to use the classes without side effects, and CI cannot import it safely.
```python
idx_model = IndexBasedVariance('1d_1y.csv')
fut_model = FuturesBasedVariance('vx_futures.csv')
plot_all(idx_model, fut_model)
```
**Recommendation:** Wrap in `def main(): ...` and `if __name__ == "__main__": sys.exit(main())`.

---

## Medium

### M1. `main.py:38-39` — `.values` access on DataFrame columns (deprecated pattern)
**Why it's a problem:** `pandas` documentation recommends using `.to_numpy()` over `.values` since 0.25. `.values` is ambiguous (might be a view, might be a copy) and pandas warns about it in some paths. Either way it's stylistically outdated.
```python
days = self.raw_df['Days'].values
vols = self.raw_df['Spot_Vol'].values
```
**Recommendation:** `days = self.raw_df['Days'].to_numpy()` and similarly for `vols`. Same fix in `plot_all`.

---

### M2. `main.py:1-3` — No `from __future__ import annotations`; no module docstring
**Why it's a problem:** No module-level docstring; type hints (where added later) will not benefit from PEP 563 forward-reference resolution. No header explaining the file's purpose.
**Recommendation:** Add a module docstring and `from __future__ import annotations` at the top.

---

### M3. `main.py:14`, `main.py:59` — No type hints on classes, methods, or attributes
**Why it's a problem:** `IndexBasedVariance.__init__(self, csv_path: str)` is not annotated. `self.raw_df`, `self.results` have no declared types. `plot_all(idx_obj, fut_obj)` has no types. Mypy cannot help; readers have to infer contracts.
**Recommendation:** Annotate everything: `csv_path: str`, `-> None`, `self.raw_df: pd.DataFrame`, `self.results: pd.DataFrame`, `def plot_all(idx_obj: IndexBasedVariance, fut_obj: FuturesBasedVariance) -> None`.

---

### M4. `main.py:5` — `clean_numeric` accepts string but doesn't validate format strictly
**Why it's a problem:** The docstring says it handles `'1,234.50'` and `'17.5'`, but it also silently accepts `'NaN'`, `'N/A'`, `''`, `'inf'`, `'1e9999'` (which becomes `inf`). The function returns `np.nan` for everything that isn't a number, conflating "not a number" with "value is missing".
```python
val = val.replace("'", "").replace(",", "").strip()
```
**Recommendation:** Explicitly handle `''`, `'nan'`, `'N/A'`, `'null'` (case-insensitive) and return `np.nan` for those, but `raise ValueError` for genuinely malformed strings like `'abc'`.

---

### M5. `main.py:8` — `str.replace("'", "")` is locale-fragile
**Why it's a problem:** European CSVs sometimes use `'` as the decimal separator (e.g. `'1.234,50'` after a `.replace('.', '')` would become `1,234,50`). Blindly stripping `'` and `,` will produce `1.23450` instead of `1234.50`. The current implementation only handles thousands-separator comma and apostrophe-quote.
```python
val = val.replace("'", "").replace(",", "").strip()
```
**Recommendation:** Detect locale (last `,` vs last `.`) or use a battle-tested parser like `babel.numbers` or `pandas.read_csv(thousands=...)` instead of manual string manipulation.

---

### M6. `main.py:33` — `IndexBasedVariance` does not handle the empty-data edge case
**Why it's a problem:** If no `day_map` keys match, `self.raw_df` is an empty `DataFrame`, and `_calculate()` then iterates `range(0)` — returning an empty result. The caller has no signal that the construction silently produced nothing.
```python
self.raw_df = pd.DataFrame(data).sort_values('Days')
self.results = self._calculate()
```
**Recommendation:** After building `raw_df`, assert `not self.raw_df.empty` and require at least two rows (a forward variance needs two endpoints).

---

### M7. `main.py:97` — `FuturesBasedVariance._calculate` uses `t1 = 0` for spot anchor with no validation
**Why it's a problem:** The first interval is `(0, fut_days[0])` and uses `spot_vix` as the rate for that period. If `spot_vix <= 0` or is `nan` (see C2), the entire `cum_var` becomes `nan` from the first step. There is no spot-anchor sanity check.
```python
t1 = 0
```
**Recommendation:** Validate `self.spot_vix > 0` after `__init__`. VIX is typically 10-80; reject anything outside `[1, 200]`.

---

### M8. `main.py:156` — X-axis label is hardcoded to `'Days from Dec 24, 2025'`
**Why it's a problem:** Hardcoded date string is a magic value. If this script is run on a different day's CSV the label lies. This couples the visualization to the day the script was first written.
```python
axes[3].set_xlabel('Days from Dec 24, 2025')
```
**Recommendation:** Accept the reference date as a parameter to `plot_all` or derive it from the CSV's first timestamp.

---

### M9. `main.py:167-168` — Hardcoded relative file paths (`'1d_1y.csv'`, `'vx_futures.csv'`)
**Why it's a problem:** Both files are looked up relative to CWD. Running from any other directory produces `FileNotFoundError`. The script is not portable to other machines or to a CI workspace.
```python
idx_model = IndexBasedVariance('1d_1y.csv')
fut_model = FuturesBasedVariance('vx_futures.csv')
```
**Recommendation:** Accept paths via `argparse` (`argparse.ArgumentParser`) or environment variables. At minimum, resolve with `pathlib.Path(__file__).parent / '1d_1y.csv'`.

---

## Low

### L1. `main.py:8` — `.replace` chain could be a single regex
**Why it's a problem:** Three chained `str.replace` calls are fine but slower than `re.sub(r"[',]", "", val)` and harder to extend.
```python
val = val.replace("'", "").replace(",", "").strip()
```
**Recommendation:** `import re; val = re.sub(r"[',]", "", val).strip()`.

---

### L2. `main.py:82` — `'These are the expiration days'` comment but variable name is `end_points`
**Why it's a problem:** Variable name and comment are slightly redundant; `end_points` is fine, but the in-line `# These are the expiration days` adds noise.
```python
end_points = self.fut_days # These are the expiration days
```
**Recommendation:** Rename to `expiries: list[int]` or drop the comment.

---

### L3. `main.py:117` — Comment `FIX:` with no ticket / PR reference
**Why it's a problem:** Bare `FIX:` comments age poorly; future readers have no way to find the context.
```python
# FIX: Use the last known value if out of bounds
```
**Recommendation:** Use `TODO(#issue-123):` referencing the issue tracker.

---

### L4. `main.py:103` — `figsize=(12, 18)` magic numbers
**Why it's a problem:** 12 and 18 inches are hardcoded. For a 4-panel plot the aspect is reasonable, but if more panels are added the layout breaks.
```python
fig, axes = plt.subplots(4, 1, figsize=(12, 18), sharex=True)
```
**Recommendation:** Compute height from panel count: `figsize=(12, 4 * n_panels)`.

---

### L5. `main.py:164` — `print(...)` for "report saved"
**Why it's a problem:** Mixing `print` with what should be a library function. A library caller cannot suppress this. A proper logger (`logging.getLogger(__name__)`) is conventional for finance code.
```python
print("Report saved as 'variance_analysis_report.png'")
```
**Recommendation:** Use `logger = logging.getLogger(__name__)`; `logger.info("Report saved as %s", path)`.

---

### L6. `main.py:101` — `def plot_all(...)` has no `path` parameter for the output
**Why it's a problem:** Output path is hardcoded at line 163. The function pretends to be reusable but is not.
```python
plt.savefig('variance_analysis_report.png')
```
**Recommendation:** `def plot_all(idx_obj, fut_obj, output_path: str | Path) -> None:`.

---

## Missing Infrastructure

### MI1. No tests anywhere
**Why it's a problem:** 168 LOC of numerical finance code with zero unit tests. `IndexBasedVariance`, `FuturesBasedVariance`, `clean_numeric`, and `get_values` all need fixtures. A single off-by-one or division-by-zero bug silently corrupts every downstream chart.
**Recommendation:** Add `tests/test_main.py` with at minimum:
- `clean_numeric` on `'1,234.50'`, `'17.5'`, `'abc'`, `''`, `np.nan`
- `IndexBasedVariance` on a 6-row fixture (one per index), assert the first row is the spot variance (no fwd calc) and last row's `Fwd_Var` matches the textbook formula
- `FuturesBasedVariance` with 3 futures and a spot anchor
- `plot_all` smoke test that it runs without raising

---

### MI2. No `requirements.txt`, `pyproject.toml`, or pinned dependencies
**Why it's a problem:** The file uses pandas, numpy, matplotlib but there is no declared dependency. Reproducibility suffers. A CI environment has no manifest to install.
**Recommendation:** Add `pyproject.toml` with `pandas>=2.0`, `numpy>=1.24`, `matplotlib>=3.7`, plus dev deps: `pytest`, `mypy`, `ruff`.

---

### MI3. No logging
**Why it's a problem:** No `import logging`, no `logger.warning(...)` calls. CSV parse failures, negative forward variances, and missing indices are all silent.
**Recommendation:** `logger = logging.getLogger(__name__)` at module top; configure in `main()` with `logging.basicConfig(level=logging.INFO)`.

---

### MI4. No `README.md` content describing how to run
**Why it's a problem:** A README exists in the repo but the script has no `--help`, no CLI, and no instructions. A user landing on this repo must read the source to understand the input format.
**Recommendation:** Document the expected CSV schema (columns, examples) and add a CLI via `argparse`.

---

### MI5. No `__all__` and no public API demarcation
**Why it's a problem:** `clean_numeric`, `IndexBasedVariance`, `FuturesBasedVariance`, `plot_all` are all module-level, but `plot_all` is a presentation concern that probably belongs in a separate module. There's no separation of computation vs. visualization.
**Recommendation:** Move plotting to `plotting.py`; keep `main.py` for the calculations. Add `__all__ = ['IndexBasedVariance', 'FuturesBasedVariance', 'clean_numeric']`.

---

## Numerical / Statistical

### N1. `main.py:43` — `t2 * (sig2**2)` — Catastrophic cancellation risk for large `t2`
**Why it's a problem:** `Total_Var = T * sigma^2` is mathematically fine but at large `T` (e.g. 365 days) and typical VIX (~15-20), values reach `365 * 0.04 = 14.6`. Subsequent subtraction `(t2 * sig2**2) - (t1 * sig1**2)` for nearby `t1, t2` (e.g. `t1=182, t2=365`, `sig1=18, sig2=20`) is `14.6 - 5.9 = 8.7`. The subtraction loses ~1 digit but is not catastrophic. **However** at the 1D vs 9D horizon where the vols are nearly identical, the cancellation can lose 4-5 digits. Worth a high-precision Kahan summation in the futures path (`cum_var`) at minimum.
```python
total_var = t2 * (sig2**2)
gap = total_var - (t1 * sig1**2)
```
**Recommendation:** Use `math.fsum` for cumulative sum in `FuturesBasedVariance._calculate`. For `gap`, no easy fix exists beyond reducing the input noise (i.e. read vols with full precision from CSV).

---

### N2. `main.py:88-89` — `fwd_var = fwd_vol**2; gap = fwd_var * (t2 - t1)` — squaring then multiplying is order-dependent
**Why it's a problem:** `(fwd_vol^2) * dt` is the same as `fwd_vol * (fwd_vol * dt)` mathematically, but in floating point `a*b*c` is not associative. The chosen order is fine but should be documented.
```python
fwd_var = fwd_vol**2
gap = fwd_var * (t2 - t1)
```
**Recommendation:** Add a comment explaining the order. Consider using `np.float64` explicitly to avoid accidental `float32` from a list-of-floats cast (line 71-72 builds `self.fut_prices` as a Python list, which is `float` = `float64` on 64-bit systems — OK, but fragile).

---

### N3. `main.py:53` — `np.sqrt(max(0, fwd_var))` — Clamping can mask real arbitrage violations
**Why it's a problem:** In a no-arbitrage world, forward variance is non-negative. If the data source is CBOE-published VIX term-structure indices, `fwd_var < 0` would indicate either (a) input data error or (b) a violation that should be flagged. Clamping silently produces a `0` row in the chart.
```python
'Fwd_Vol': np.sqrt(max(0, fwd_var)),
```
**Recommendation:** Same as H3 — log and raise an exception in a "strict" mode; clamp and warn in default mode.

---

### N4. `main.py:48-49` — `gap / (t2 - t1)` — No division-by-zero / sign check
**Why it's a problem:** Already covered as Critical C3 for the `t2 == t1` case, but the **sign** of the denominator matters: `t2 - t1` is always positive because the source `Days` column is sorted ascending in the constructor. However, if the sort is removed or the CSV reorders rows, negative intervals produce negative forward variance. No assertion enforces monotonicity.
```python
gap = total_var - (t1 * sig1**2)
fwd_var = gap / (t2 - t1)
```
**Recommendation:** `assert (np.diff(days) > 0).all()` at the top of `_calculate`.

---

### N5. `main.py:125-126` — `np.interp` linearly interpolates a step function
**Why it's a problem:** Forward variance in panel 1's underlying `Total_Var` is a piecewise-linear function (sum of step-wise constant forward variances times dt). But in panel 2, `get_values` returns the **constant** forward variance over each interval. So `np.interp` on `Total_Var` is correct, but the chart label "Forward Variance Rate" in panel 2 shows step-function values that are then plotted as line segments — visually misleading. The `is_step=True` parameter is dead code (`is_step` is unused).
```python
def get_values(df, col, grid_days, is_step=True):
```
**Recommendation:** Either use `plt.step(..., where='mid')` for panel 2 and 3, or remove the unused `is_step` parameter.

---

### N6. `main.py:71-72` — `tolist()` from filtered DataFrame loses dtypes and may cast ints to floats
**Why it's a problem:** `futs['Last'].tolist()` returns Python floats; `futs['Days to Last Trading Day'].tolist()` returns the underlying dtype (likely `float64` because of NaN handling). If `'Days to Last Trading Day'` contains NaNs, they silently appear in `self.fut_days` and later `t2 - t1` propagates `nan`. The `dropna` on line 70 should handle this, but only if the column exists and is correctly typed.
```python
self.fut_prices = futs['Last'].tolist()
self.fut_days = futs['Days to Last Trading Day'].tolist()
```
**Recommendation:** Assert `not any(np.isnan(self.fut_days))` and `not any(np.isnan(self.fut_prices))` after construction.

---

## Recommended Priority Order

1. **C1-C4** — fix the silent-failure paths before doing anything else.
2. **H1-H3, N3** — wire up validation and logging so silent corruption becomes loud.
3. **H4-H7** — close figures, add `__main__` guard, fix plot interpolation logic.
4. **M-series, L-series** — type hints, magic numbers, hardcoded paths.
5. **MI-series, N1-N2** — add tests, pyproject, Kahan summation.

---

*End of review.*
