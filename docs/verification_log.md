AI use: code drafted with AI assistance, reviewed and tested by the author.

# Verification log

## 2026-12-08 — `prescaler.v` and `sync2.v`

* **Modules verified:** `src/prescaler.v`, `src/sync2.v`
* **How run:**
  * Lint: `/home/digant/oss-cad-suite/bin/verilator --lint-only -Wall src/prescaler.v` and `src/sync2.v` (0 warnings)
  * RTL unit tests: `make` in `test/unit/` (Icarus Verilog 14.0 + cocotb 2.1.0 via OSS CAD Suite, `TESTS=7 PASS=7 FAIL=0 SKIP=0`)
  * Golden model regression: `/home/digant/oss-cad-suite/bin/tabbypy3 -m pytest tests_py -q` (`18 passed`)

| Test (`test/unit/test_unit.py`) | Result | What it proves |
| :--- | :--- | :--- |
| `test_prescaler_periods` | PASS | For `clk_div` in `[0, 1, 2, 5, 255]`, ticks occur at clocks `N+1, 2*(N+1), ..., 6*(N+1)` after reset |
| `test_prescaler_clr_restarts` | PASS | Mid-count `clr` pulse clears `cnt` to `0` and restarts the first-tick delay at `N+1` |
| `test_prescaler_lower_clk_div_mid_run` | PASS | Lowering `clk_div` from `200` to `3` while `cnt > 3` produces an immediate tick on the next clock, then period `4` (`>=` behavior, no wrap stall) |
| `test_prescaler_reset_and_clr_preserves_clk_div` | PASS | `rst_n` low clears `cnt`; `clr` restarts counting without disturbing `clk_div` period |
| `test_sync2_two_clock_latency_per_bit` | PASS | All 12 bits (`W=12`) independently propagate rising and falling edges from `d` to `q` in 2 clocks |
| `test_sync2_reset_overrides_all_ones` | PASS | `rst_n` low forces `q = 0` even when `d = 0xFFF`, and `q` resumes 2-clock tracking after release |
| `test_model_vs_rtl_prescaler_and_sync2` | PASS | Cycle-for-cycle agreement between `Emulator.step()` and RTL `prescaler` ticks + `sync2` outputs across dynamic `clk_div` changes and 12-bit inputs |
