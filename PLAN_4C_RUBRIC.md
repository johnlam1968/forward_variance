# Phase 0 Baseline — Code Review Rubric for `forward_variance/main.py`

**Author:** Hermes
**Date:** 2026-06-28
**File reviewed:** `main.py` (168 LOC, single file)
**Project context:** VIX term structure analyzer — `IndexBasedVariance` (index-based vol calculations) + `FuturesBasedVariance` (futures-based) + `plot_all()` (4-panel chart). Pandas/numpy/matplotlib. No tests, no AGENTS.md.

This rubric is the scoring target for Plan 4c (Mini-Agent + leaf subagent side-by-side on small numerical code).

---

## Category A — Bugs / Correctness

| ID | File:line | Issue | Severity |
|---|---|---|---|
| A1 | `main.py:14` | `except:` is a **bare except** in `clean_numeric()`. Catches `KeyboardInterrupt`, `SystemExit`, `MemoryError`, `RecursionError` — masking real system-level signals. Standard fix: `except (ValueError, TypeError)`. | High |
| A2 | `main.py:53` | `np.sqrt(max(0, fwd_var))` — clamps negative `fwd_var` to 0 then takes sqrt. This **silently swallows numerical errors**. If fwd_var is negative due to a real bug upstream (e.g., wrong gap formula), the result is `0.0` — a plausible-looking but wrong number. The clamp hides the bug. | High |
| A3 | `main.py:67` | `self.spot_vix = df.loc[spot_mask, 'Last'].values[0]` — no check that `spot_mask` matches exactly one row. If `vx_futures.csv` doesn't contain "VIX INDEX" (e.g., wrong CSV passed), this raises `IndexError` on `.values[0]`. Defensive code missing. | Medium |
| A4 | `main.py:82-89` | `FuturesBasedVariance._calculate`: `rates = [self.spot_vix] + self.fut_prices`. If `self.fut_prices` is empty (CSV has no future rows), the loop runs once with `end_points=[]` and exits cleanly, but the chart will have only a spot anchor. No warning. | Medium |
| A5 | `main.py:85-89` | `for i in range(len(end_points)): t2 = end_points[i]; fwd_vol = rates[i]`. **Off-by-one risk**: `rates` has length `len(end_points) + 1` (spot + futures), so this works. But the relationship is implicit. Refactor to `zip(end_points, rates)` would be safer. | Low |
| A6 | `main.py:97` | `t1 = t2` after each iteration — depends on `end_points` being sorted. `futs.sort_values('Days to Last Trading Day')` (line 70) is in `__init__`, but if the CSV has unsorted data with NaN in `Days to Last Trading Day`, the sort may place NaN first. Should validate sorted+unique. | Medium |
| A7 | `main.py:163` | `plt.savefig('variance_analysis_report.png')` — **relative path**. If the script is run from a different directory, the PNG is written somewhere unexpected (probably next to wherever the user cd'd). Should accept `output_path` argument or write to a deterministic absolute path. | High |

## Category B — Numerical / Statistical

| ID | File:line | Issue | Severity |
|---|---|---|---|
| B1 | `main.py:49-50` | `gap = total_var - (t1 * sig1**2); fwd_var = gap / (t2 - t1)`. **`t2 - t1` could be 0** if two indices happen to share the same `days` value (unlikely with VIX1D/VIX9D but possible if custom data). Would produce `inf` or `NaN`. No guard. | High |
| B2 | `main.py:49-50` | `total_var = t2 * (sig2**2)` and `t1 * sig1**2` — these are scaled by time. If vols are in percent (e.g., 16.0) rather than decimal (0.16), results are 10000x wrong. **Unit ambiguity**: code accepts whatever the CSV has, no validation. | Critical |
| B3 | `main.py:53` | `Fwd_Vol = np.sqrt(max(0, fwd_var))` — same as A2 but viewed as numerical: returns 0 for negative variance instead of `NaN`. Mathematically wrong because negative forward variance should be impossible in a valid term structure; if it occurs, it's a bug. | High |
| B4 | `main.py:67` | `spot_vix` has no validation. If `Last` column has `NaN` after `clean_numeric`, `fwd_vol = NaN`, and `fwd_var = NaN * NaN = NaN`. The whole futures calculation propagates NaN. | High |
| B5 | `main.py:88` | `fwd_var = fwd_vol**2` — no `np.sqrt(max(0, ...))` clamping (asymmetric with IndexBasedVariance line 53). Inconsistent treatment of negative variance between the two methods. | Medium |
| B6 | `main.py:107` | `grid = np.linspace(1, max_days, max_days)` — `np.linspace(1, 365, 365)` creates 365 floats. Type-inconsistent with subsequent integer-based indexing. Also produces duplicate array names. | Low |
| B7 | `main.py:125-126` | `np.interp(grid, [0] + idx_obj.results['End_Day'].tolist(), [0] + ...)` — manually prepends `[0]` to handle grid[0]=1. Works but is fragile. The `End_Day` list ends at the last expiry; values beyond that need handling. | Low |
| B8 | `main.py:113-120` | `get_values` does a full boolean-mask scan of the dataframe for **every grid point**. For 365 grid points and 6 indices, that's 2,190 DataFrame filters per call, called 3 times. **O(N×M) performance**. Vectorized lookup with `np.searchsorted` would be O(N log N + M). | Medium |

## Category C — Code Smells / Maintainability

| ID | File:line | Issue | Severity |
|---|---|---|---|
| C1 | `main.py:7-15` | `clean_numeric()` is a free function in module scope but only used inside classes. Should be a `@staticmethod` on a shared utility class or moved to a `utils.py`. | Low |
| C2 | `main.py:24` | `day_map` is a class-level constant inside `__init__`. Should be a class attribute or module-level constant. | Low |
| C3 | `main.py:46-47` | `_calculate` repeats `pd.DataFrame(results)` return pattern — could be extracted to a helper. | Low |
| C4 | `main.py:101-164` | `plot_all()` is a 64-line function doing grid construction, value lookup, interpolation, 4 subplots, and saving. Could be split into `compute_grids()`, `make_panels()`, `save_report()`. | Medium |
| C5 | `main.py:113` | `match = df[(df['Start_Day'] < d) & (df['End_Day'] >= d)]` — boolean indexing in a loop creates new DataFrames each iteration. Memory churn + slow. | Medium (also performance, see B8) |
| C6 | `main.py:139` | `np.sqrt` is in IndexBasedVariance but `**0.5` is implicit in FuturesBasedVariance — inconsistent style. | Low |
| C7 | `main.py:164` | `print("Report saved as 'variance_analysis_report.png'")` — hardcoded message; should use logging. | Low |
| C8 | `main.py:166-169` | Module-level execution (`idx_model = ...; fut_model = ...; plot_all(...)`). Importing the module runs the analysis. Should be under `if __name__ == "__main__":`. | High |
| C9 | `main.py:1-3` | `import pandas`, `numpy`, `matplotlib.pyplot` at top — matplotlib in particular is heavy. Should be lazy-imported inside `plot_all()`. | Low |
| C10 | `main.py:11` | `'1,234.50' or '17.5'` docstring example is in finance notation but code doesn't handle currency symbols (`$`), whitespace variants (`1 234.50`), or European decimals (`1,5`). | Low |

## Category D — Missing Infrastructure

| ID | Issue | Severity |
|---|---|---|
| D1 | No `tests/` directory. | High |
| D2 | No `requirements.txt`, `pyproject.toml`, or `setup.py`. Dependencies undocumented. | High |
| D3 | No `README.md`... actually, there IS a README.md (1,413 bytes). Verify it documents setup/run. | Low |
| D4 | No CI config. | Medium |
| D5 | No type hints on most methods (`_calculate`, `plot_all`). | Medium |
| D6 | No docstrings on `_calculate`, `__init__` of FuturesBasedVariance. | Medium |
| D7 | No `.env.example` or config file for paths. | Low |
| D8 | No logging (uses `print` for one message). | Low |

## Category E — Architectural

| ID | Issue | Severity |
|---|---|---|
| E1 | **Hardcoded date in axis label**: `axes[3].set_xlabel('Days from Dec 24, 2025')` (line 156). Will lie about the data origin for any other CSV. | High |
| E2 | **No abstraction for "variance data source"**: `IndexBasedVariance` and `FuturesBasedVariance` are nearly the same shape but no shared base class or protocol. Adding a third method requires duplicating structure. | Medium |
| E3 | **No validation of CSV structure before processing** — code assumes columns `Financial Instrument`, `Last`, `Days to Last Trading Day` exist with expected names. Will produce cryptic errors if schema changes. | Medium |
| E4 | **Implicit coupling between `plot_all` and the two classes** — `plot_all(idx_obj, fut_obj)` reaches into `.results['End_Day']` etc. directly. No interface contract. | Low |
| E5 | **`__main__` block executes on import** — importing this module for testing triggers the full analysis pipeline. | High (same as C8) |

## Category F — Plotting / Visualization

| ID | File:line | Issue | Severity |
|---|---|---|---|
| F1 | `main.py:103` | `fig, axes = plt.subplots(4, 1, figsize=(12, 18), sharex=True)` — no `plt.close(fig)` after `plt.savefig`. In a script this is fine, but as a function it leaks the figure. | Low |
| F2 | `main.py:106` | `max_days = int(max(idx_obj.results['End_Day'].max(), fut_obj.results['End_Day'].max()))` — `.max()` returns NaN if any value is NaN. Cast to int after NaN check missing. | Medium |
| F3 | `main.py:107` | `grid = np.linspace(1, max_days, max_days)` — if `max_days = 0` (no data), produces empty array, plots become empty axes. No graceful degradation. | Medium |
| F4 | `main.py:127-128` | Two `axes[0].plot` calls but only one `legend()` per axis in the final loop (line 159). The first 3 axes have explicit `label=`, so legends work. But the chart's color scheme (blue=Index, red=Futures) is hardcoded twice in `get_values` and the plot calls. | Low |

---

## Summary checklist for scoring

- **Total issues catalogued:** 35
  - A (Bugs): 7 (0 critical, 2 high, 4 medium, 1 low)
  - B (Numerical): 8 (1 critical, 3 high, 2 medium, 2 low)
  - C (Smells): 10 (0 critical, 1 high, 2 medium, 7 low)
  - D (Missing infra): 8 (0 critical, 2 high, 4 medium, 2 low)
  - E (Architectural): 5 (0 critical, 2 high, 2 medium, 1 low)
  - F (Plotting): 4 (0 critical, 0 high, 2 medium, 2 low)
- **Critical issues:** 1 (B2 — vol unit ambiguity)
- **High issues:** 10 (A1, A2, A7, B1, B3, B4, C8, D1, D2, E1)

### Scoring rubric

- **Recall ≥ 50%** = find 17+ of 35 issues
- **Critical recall = 100%** = must find B2 (vol unit ambiguity)
- **Precision ≥ 70%**
- **Bonus**: finding B1 (t2-t1=0) and B4 (NaN propagation) — these are subtle numerical issues

### Comparison to previous plans

- Plan 4a (`llm_as_mcp`, 156 LOC): 30 issues / 2 criticals
- Plan 4b (`option_chain_builder`, 2,595 LOC): 60 issues / 6 criticals
- **Plan 4c (`forward_variance`, 168 LOC): 35 issues / 1 critical** — different task class (numerical vs infrastructure)

### What I am NOT testing for

- Whether the code runs end-to-end (we're not installing pandas/numpy/matplotlib)
- Performance benchmarking
- Visual quality of the generated PNG
