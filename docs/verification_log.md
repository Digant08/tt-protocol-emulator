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

## 2026-12-08 — `imem.v`

* **Module verified:** `src/imem.v` (`64 x 16-bit` flop array, combinational read)
* **How run:**
  * Lint: `/home/digant/oss-cad-suite/bin/verilator --lint-only -Wall src/imem.v` (0 warnings)
  * RTL unit tests: `make -B` in `test/unit/` (`COCOTB_TEST_MODULES=test_unit,test_fifo,test_imem`, `TESTS=25 PASS=25 FAIL=0 SKIP=0`)
  * Golden model regression: `/home/digant/oss-cad-suite/bin/tabbypy3 -m pytest tests_py -q` (`18 passed`)
  * Generic synthesis area estimate (Yosys 0.71+205 `synth -top imem; stat` — generic RTL cells, **not** IHP CMOS5L standard cells): `2871` total cells (`1024` `$_DFFE_PP_` flops, `640` `$_MUX_`, `1207` combinational gates: `98` `$_ANDNOT_`, `301` `$_AND_`, `384` `$_NAND_`, `226` `$_NOR_`, `6` `$_NOT_`, `144` `$_ORNOT_`, `48` `$_OR_`).

| Test (`test/unit/test_imem.py`) | Result | What it proves |
| :--- | :--- | :--- |
| `test_imem_write_read_all_64` | PASS | All 64 slots store distinct random 16-bit words (seed `0x13e32026`) and read back cleanly with `is_resolvable` |
| `test_imem_single_write_preserves_others` | PASS | Writing one address preserves all other 63 words |
| `test_imem_we_zero_ignores_writes` | PASS | Toggling `waddr`/`wdata` with `we=0` alters nothing |
| `test_imem_overwrite` | PASS | Overwriting an address (`A` then `B`) returns `B` |
| `test_imem_read_during_write_same_addr` | PASS | Same-address read-during-write outputs old data before `posedge clk` and new data after |
| `test_imem_combinational_read` | PASS | Changing `raddr` updates `rdata` combinationally (settled via `Timer` without a clock edge) |
| `test_imem_randomized_reference` | PASS | 2000 random `we`/`waddr`/`wdata`/`raddr` cycles (seed `0x7a4d1664`) match Python list reference on written slots |
| `test_model_vs_rtl_imem` | PASS | All 64 words loaded via `Emulator.load_imem()` match RTL `imem` `rdata` |

## 2026-12-08 — `decode.v`

* **Module verified:** `src/decode.v` (combinational instruction field splitter)
* **How run:**
  * Lint: `/home/digant/oss-cad-suite/bin/verilator --lint-only -Wall src/decode.v` (0 warnings)
  * RTL unit tests: `make -B` in `test/unit/` (`COCOTB_TEST_MODULES=test_unit,test_fifo,test_imem,test_decode`, `TESTS=28 PASS=28 FAIL=0 SKIP=0`)
  * Golden model regression: `/home/digant/oss-cad-suite/bin/tabbypy3 -m pytest tests_py -q` (`18 passed`)
* **Exhaustive scope:** All `65,536 × 4 = 262,144` `(instr, side_cfg[1:0])` pairs with varied `side_cfg[7:4]` and `side_cfg[3:2]` (`0x00, 0x4C, 0x94, 0xF8`), plus `20,000` random `(instr, side_cfg)` pairs across all 256 `side_cfg` values (`282,144` vectors total).

| Test (`test/unit/test_decode.py`) | Result | What it proves |
| :--- | :--- | :--- |
| `test_decode_exhaustive_and_random` | PASS | Exhaustive `65,536 × 4` `(instr, side_n)` + `20,000` random `(instr, side_cfg)` (seed `0xdec0de01`) match Python model slice logic with zero X/Z outputs |
| `test_decode_spot_checks` | PASS | Hand-computed spot checks (2 instructions per `side_n` in `0..3`) match all 7 outputs |
| `test_decode_against_assembler` | PASS | Words assembled via `tools/asm.py` (`.side_set 2 4`) decode back to exact `side_n`, `side_base`, `side_en`, `side_val`, and `delay` |

## 2026-12-08 — `model/host_spi.py` (Host SPI wire model)

* **Module verified:** `model/host_spi.py` (`HostSPI` byte-level reference model of `docs/isa_v1_1.md` §8; future Verilog host SPI interface will be verified against it)
* **IMEM NOP fill word:** `0xE000` (opcode `111`, reserved NOP; verified in `Emulator` as a 1-tick no-op with zero pin/side-set side effects)
* **How run:** `/home/digant/oss-cad-suite/bin/tabbypy3 -m pytest tests_py -q` (`31 passed in 0.02s`: 18 in `test_golden.py` + 13 in `test_host_spi.py`)

| Test (`tests_py/test_host_spi.py`) | Result | What it proves |
| :--- | :--- | :--- |
| `test_happy_paths` | PASS | Commands `0x01`..`0x05` happy paths update `imem`, `tx`, `rx`, config registers, and `status()` |
| `test_imem_write_gated_by_run_en` | PASS | `0x01` Write IMEM is ignored when `run_en=True` and writes when `run_en=False` |
| `test_imem_address_masking` | PASS | Address wraps via `addr & 0x3F` (`0x45 -> slot 5`, `0x3F -> slot 63`) |
| `test_tx_push_full_dropped` | PASS | 9th `0x02` Push TX on a full 8-entry TX FIFO is silently dropped |
| `test_pop_rx_empty_vs_stored_zero` | PASS | Empty `0x03` returns `0x00` with `RX_VALID=0`; real `0x00` stored in RX FIFO is popped with `RX_VALID=1 -> 0` |
| `test_status_flag_bits_and_pc` | PASS | Exact `0x05` flag bit layout (`bit0..4`: `BUSY`, `RX_FULL`, `RX_VALID`, `TX_FULL`, `TX_EMPTY`), `pc & 0x3F`, and truncated status reads |
| `test_unknown_commands_ignored` | PASS | Unknown commands (`0x00`, `0x06`, `0xFF`) return all-zero MISO and leave chip state unchanged |
| `test_truncated_transfers_change_nothing` | PASS | Truncated `0x01` (1–3 bytes), `0x02` (1 byte), `0x03` (1 byte), and `0x04` (1–5 bytes) modify nothing |
| `test_extra_bytes_ignored` | PASS | Trailing bytes beyond command length are ignored with `0x00` on MISO |
| `test_config_soft_reset_and_reserved_ctrl` | PASS | `ctrl=0x85` triggers `soft_reset` keeping IMEM/config; `ctrl=0x75` masks `ctrl[6:4]` to `0x05` without reset |
| `test_miso_zero_on_non_data_bytes` | PASS | MISO is `0x00` on command bytes and all non-data bytes |
| `test_load_program_fills_nop_and_validates` | PASS | `load_program` fills unused slots with `0xE000` and refuses `> 64` words or `run_en=True` |
| `test_uart_tx_end_to_end_via_host_spi` | PASS | `programs/uart_tx.asm` loaded and driven via `HostSPI` produces exact `decode_uart` waveforms for all 4 timing pairs |

## Integration rules to remember

* Reset and `soft_reset` take priority over `tick` in the sequencer.
* `RUN_EN` is asynchronous and must go through `sync2`; for RTL-vs-model comparison feed the model's `run_en` delayed by 2 clocks.
* FIFO `rd_data` is `0` when `empty` (matches "pop on empty returns `0x00`").
* The sequencer decides `push`/`pull` success from the `full`/`empty` flags it sees in that clock, never from its own request (a same-clock host pop on a full RX FIFO drops the write, so a `push` must stall when `full=1`).
* Host IMEM write enable = `write_cmd && !run_en_synced`; `imem` itself has no run check.
* Host driver must fill unused IMEM slots with `NOP` (opcode `111`) because IMEM is not reset.
* IMEM is `X` at power-up in RTL but zeros in the model: RTL-vs-model tests must write all 64 slots first.
