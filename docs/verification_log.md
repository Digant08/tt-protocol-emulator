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

## 2026-12-08 — `prescaler.v` `en` (pause) and `fifo8x8.v`

* **Modules verified:** `src/prescaler.v` (`en` pause input), `src/fifo8x8.v`
* **How run:**
  * Lint: `/home/digant/oss-cad-suite/bin/verilator --lint-only -Wall src/prescaler.v` and `src/fifo8x8.v` (0 warnings)
  * RTL unit tests: `make` in `test/unit/` (Icarus Verilog 14.0 + cocotb 2.1.0, `COCOTB_TEST_MODULES=test_unit,test_fifo`, `TESTS=17 PASS=17 FAIL=0 SKIP=0`)
  * Golden model regression: `/home/digant/oss-cad-suite/bin/tabbypy3 -m pytest tests_py -q` (`18 passed`)

| Test (`test/unit/test_unit.py`, `test_fifo.py`) | Result | What it proves |
| :--- | :--- | :--- |
| `test_prescaler_pause_with_en` | PASS | `en=0` freezes `cnt` and forces `tick=0`; resuming keeps the exact remaining clocks to the next tick unchanged |
| `test_model_vs_rtl_prescaler_and_sync2` (extended) | PASS | `Emulator` and RTL `prescaler`+`sync2` stay cycle-accurate under random `en`/`run_en` toggling, dynamic `clk_div`, and random 12-bit inputs |
| `test_fifo_reset_state` | PASS | Reset initializes `empty=1`, `full=0`, `rd_data=0x00` |
| `test_fifo_fill_drop_and_drain` | PASS | 8 distinct pushes set `full=1`, 9th push is dropped, drain preserves FIFO order and returns to `empty=1`, `rd_data=0x00` |
| `test_fifo_rd_en_on_empty_ignored` | PASS | `rd_en` while empty does not corrupt pointers or alter subsequent pushes |
| `test_fifo_front_visible_without_rd_en` | PASS | Front byte is immediately visible on `rd_data` without `rd_en` and holds until popped |
| `test_fifo_wrap_around` | PASS | 3-bit `wp`/`rp` pointers wrap multiple times across 60 pushes/48+ pops at varying occupancy with exact byte order |
| `test_fifo_simultaneous_wr_rd` | PASS | Simultaneous `wr_en+rd_en`: mid occupancy keeps count unchanged; empty writes only; full reads only and drops write |
| `test_fifo_clr_empties_and_recovers` | PASS | `clr` clears flags and sets `rd_data=0x00` even with simultaneous `wr_en/rd_en`, then FIFO operates normally |
| `test_fifo_randomized_reference` | PASS | 3000 clocks of random `wr_en`/`rd_en`/`wr_data`/`clr` (seed `0x51f02026`) match Python `deque` on `full`, `empty`, and `rd_data` every clock |
| `test_model_vs_rtl_fifo_sequence` | PASS | Matches `Emulator` TX FIFO (`tx_push` + `pull` execution) `tx_full`/`tx_empty` flags and popped byte values |

## Integration rules to remember

* Reset and `soft_reset` take priority over `tick` in the sequencer.
* `RUN_EN` is asynchronous and must go through `sync2`; for RTL-vs-model comparison feed the model's `run_en` delayed by 2 clocks.
* FIFO `rd_data` is `0` when `empty` (matches "pop on empty returns `0x00`").
