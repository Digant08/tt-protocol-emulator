# Project Context: Jane Street × Tiny Tapeout Protocol Emulator ASIC (v1.1)

> Paste this file when starting a new AI session. Authoritative ISA & host wire spec: `docs/isa_v1_1.md` (includes `## 8. Host interface (SPI wire format)`).

## 1. Repository & Target Silicon
* **Repo / Module:** `Digant08/tt-protocol-emulator`, top module `tt_um_digant08_protocol_emulator`
* **Competition / Deadline:** Jane Street × Tiny Tapeout Protocol Emulator ASIC — **Jan 18, 2027 (11:59 PM AoE)**; March 2027 IHP `130nm CMOS5L` (`ihp-sg13cmos5l`), `8x4` tiles (~1.0 mm², ~32k logic cells), up to **60 MHz** `clk`, active-low `rst_n` (state lost on power-down; reload via SPI after reset).
* **Local Env (Ubuntu):** `/home/digant/Desktop/tt-protocol-emulator`, OSS CAD Suite (`~/oss-cad-suite/bin`: `iverilog`, `verilator`, `tabbypy3` + `pytest`/`cocotb`).
* **Philosophy:** Spec-first, human-designed RTL; AI assists with verification, tooling, review, and docs (disclose AI usage in final write-up).

## 2. Architecture & ISA v1.1 Summary (`docs/isa_v1_1.md`)
* **Pins (`info.yaml`):**
  * Host in (`ui_in[3:0]`): `HOST_SCK`, `HOST_MOSI`, `HOST_CS_N`, `RUN_EN`
  * Host out (`uo_out[3:0]`): `HOST_MISO`, `TX_FULL`, `RX_VALID`, `BUSY`
  * Protocol I/O: `IO0..7` = `uio[7:0]` (ids `0..7`, optional open-drain via `od_mask`), `POUT0..3` = `uo_out[7:4]` (ids `8..11` write), `PIN0..3` = `ui_in[7:4]` (ids `8..11` read); ids `12..15` no pin (`12`/`15` NULL, `13` `X`, `14` `Y` for `OUT`).
* **Storage & Sync:** `64 x 16-bit` IMEM (`PC` `0..63`), `8 x 8-bit` TX/RX FIFOs, 8-bit `OSR`/`ISR`, 8-bit `X`/`Y`, 16-bit `CLK_DIV`, config (`CLK_DIV`, `ctrl`, `od_mask`, `side_cfg`), 2-FF sync on all 12 readable protocol pins (`IO0..7`, `PIN0..3`).
* **16-bit Instruction Word:** `[15:13] op | [12:8] field | [7:0] operand` (`N = side_cfg[1:0]`: `N=0` -> 5-bit delay `0..31`; `N>0` -> `{side_en, side_val[N-1:0], delay[3-N:0]}` on `side_base..side_base+N-1`, `BASE+N <= 12`).
  * `000` `SET`: `[7]` tgt (`0` val, `1` `oe`), `[6]` val, `[3:0]` pin
  * `001` `OUT`: `[7:4]` dest (`0..11`, `12/15` NULL, `13` `X`, `14` `Y`), `[3]` dir (`0` LSB, `1` MSB), `[2:0]` `n-1`
  * `010` `IN`: `[7:4]` pin (`0..11`), `[3]` dir, `[2:0]` `n-1`
  * `011` `WAIT`: `[7]` level, `[3:0]` pin
  * `100` `JMPA`: `[7:6]` cond (`00` always, `01` `X-- != 0`, `10` `Y-- != 0`, `11` `TX_EMPTY`), `[5:0]` target
  * `101` `MOV`: `[7:6]` sub-op (`00` `X<-imm`, `01` `Y<-imm`, `10` `pull`, `11` `push` + clear `ISR`), `[5:0]` imm
  * `110` `JMPB`: `[7:6]` cond (`00` `jmp_pin==1`, `01` `jmp_pin==0`, `10` `X!=0`, `11` `X==0`), `[5:0]` target
  * `111` reserved (`NOP`)
* **Cycle Semantics:** 1 tick per `CLK_DIV+1` clocks (`RUN_EN=0` pauses prescaler/sequencer); instructions take `1+delay` ticks (multi-bit `OUT`/`IN`: `n*(1+delay)` ticks). Outputs are registered; reads see 2-FF sync latency. `OUT` to `X`/`Y` clears dest at bit 0. Stalls (`WAIT`/`pull`/`push`) re-evaluate every tick; side-set applies every tick and wins pin conflicts.
* **Host SPI (`docs/isa_v1_1.md` §8):** Mode 0, MSB-first, `SCK <= clk/8`; cmds `0x01` Write IMEM (`RUN_EN=0`), `0x02` Push TX, `0x03` Pop RX, `0x04` Config (`CLK_DIV`, `ctrl`, `od_mask`, `side_cfg`), `0x05` Status (`flags` + `PC[5:0]`). Hard reset zeroes config; `ctrl[7]` `soft_reset` keeps IMEM, config, and sync flops.

## 3. Current Status
* **Template & CI:** `info.yaml` (`8x4`, pinout), `docs/info.md`, and GitHub Actions (`test`, `gds`, `docs`) set up and green on baseline.
* **Golden Model & Toolchain:** `model/emulator.py`, `tools/asm.py`, 3 example programs (`programs/uart_tx.asm`, `spi_master.asm`, `i2c_write.asm`), and `15/15` passing tests (`tests_py/test_golden.py`).
* **RTL:** Not started yet (`src/project.v` is still the template adder stub).

## 4. Open Items & Next Steps
* **DONE:**
  * Host SPI wire format specified (`docs/isa_v1_1.md` §8).
  * `PROJECT_CONTEXT.md` updated to v1.1.
* **OPEN:**
  * Implement synchronous RTL modules in `src/` and verify cycle-level agreement against `model/emulator.py` via `cocotb`.
  * Keep `docs/verification_log.md` updated throughout the RTL verification phase.
  * Refine `BUSY` beyond mirroring `RUN_EN` if needed by the host driver.
  * Decide IMEM flops vs. IHP `RM_IHPSG13_1P_256x16` SRAM macro from synthesis area.
  * Add stretch protocol `.asm` program(s), run gate-level simulation (`make -B GATES=yes`), and complete final `docs/info.md` + `README.md` write-up & AI disclosure.
