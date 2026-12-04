# Project Context: Jane Street × Tiny Tapeout Protocol Emulator ASIC

> **How to use this file:** Save this as `PROJECT_CONTEXT.md` in your repository (`~/tt-protocol-emulator/PROJECT_CONTEXT.md`). Whenever you start a new chat with any AI assistant, paste this file first and state which Phase/Step you are currently working on so it has full context without needing prior chat history.

---

## 1. Developer & Repository Baseline
* **Developer:** Digant Panara (GitHub: `Digant08`, B.Tech 2nd-year ECE student at IIT Roorkee)
* **Repository:** [Digant08/tt-protocol-emulator](https://github.com/Digant08/tt-protocol-emulator) (Public, created from the `main` branch of `TinyTapeout/ttihp-verilog-template`)
* **Top-Level Verilog Module:** `tt_um_digant08_protocol_emulator`
* **Configured Area:** `tiles: "8x4"` in `info.yaml`
* **Development OS:** Native **Ubuntu Linux** (do 100% of Verilog simulation, `cocotb`, Python tooling, and local LibreLane GDS hardening on Ubuntu—avoid splitting across Windows)
* **Local Toolchain Installed:**
  * OSS CAD Suite (`~/oss-cad-suite/bin` in `PATH`: `iverilog`, `verilator`, `yosys`, `gtkwave`)
  * Python virtual environment at `~/tt-venv` (`cocotb`, `pytest`)
* **Engineering Philosophy:**
  * **Spec-first, human-designed hardware:** Block diagrams, custom ISA, finite state machines (FSMs), register maps, and core RTL in `src/` are designed, written, and verified in waveforms by the user.
  * **AI role:** Verification partner, code reviewer, `cocotb` testbench helper, Python assembler assistant, and documentation editor—never a blind black-box generator.
  * **Transparency:** Any AI usage must be honestly documented in the final project write-up as required by the competition.

---

## 2. Official Competition Rules, Deadlines & Judging Criteria
* **Event:** Jane Street Protocol Emulator ASIC Competition, fabricated through Tiny Tapeout.
* **Submission Deadline:** **January 18, 2027, at 11:59 PM AoE** (Anywhere on Earth).
* **Winners & Fabrication:** Around **4 winning designs** announced in **early February 2027**, targeting the **March 2027 IHP CMOS5L shuttle** (subject to foundry schedule). Winners receive their fabricated chip mounted on a Tiny Tapeout demo board.
* **Core Engineering Challenge:**
  * Build an open-source, **general-purpose, post-silicon reprogrammable** protocol emulator ASIC—not just hardcoded fixed peripherals.
  * **Baseline protocols:** UART, SPI, and I2C.
  * **Stretch protocols:** Low-speed USB, 10 Mbit Ethernet, Dallas 1-Wire, WS2812B (NeoPixel), PS/2, or JTAG.
  * **Mandatory Software Toolchain:** Must include tools (e.g., an assembler or compiler) so others can write new programs for the chip, plus working example programs for every supported protocol.
* **How Submissions Are Judged:**
  1. **True Post-Fabrication Flexibility:** Whether someone can write a brand-new program for your chip *after* it is manufactured and make it speak a protocol you never originally planned for.
  2. **Architecture & Verification Quality:** A design with fewer protocols but a clean architecture, strong verification (including gate-level simulation), and clear documentation can beat a complex, poorly verified design.
  3. **Smart Area Utilization:** Smaller designs are permitted, but every winner receives a full `8x4` slot, so designs that make strong use of the `8x4` tile area are favored.
  4. **Write-Up Quality:** Heavily weighted—must clearly explain the architecture, ISA, verification strategy, custom flows, and AI usage.
* **Team & Open-Source Policy:** Solo or team (no size limit, 1 entry per team). Open source required; building in public is encouraged. Official questions email: `asic-competition@janestreet.com`.

---

## 3. Target Silicon & Tiny Tapeout Hardware Constraints
* **Foundry Process:** IHP 130nm `CMOS5L` (`ihp-sg13cmos5l`).
* **Area Budget (`8x4` tiles):**
  * 32 tiles total, each approximately $202\,\mu\text{m} \times 155\,\mu\text{m}$, giving roughly **$1.0\,\text{mm}^2$** of nominal tile area.
  * Rough gate budget: **~1,000 logic cells per tile** (~32,000 logic cells total before clock-tree buffers and routing overhead—aim to keep utilization under ~75–80% for clean routing).
  * **Memory Option:** For large instruction or data buffers, the IHP `RM_IHPSG13_1P_256x16` SRAM macro (`256 x 16` bits, $236.8\,\mu\text{m} \times 118.78\,\mu\text{m}$) is far more compact than flip-flop arrays; note that its inputs must be driven through registers and it has a 1-cycle read latency.
* **Available Pins (24 User Digital I/Os + Control):**
  * `ui_in[7:0]` — 8 dedicated input pins.
  * `uo_out[7:0]` — 8 dedicated push-pull output pins (no output enable).
  * `uio_in[7:0]`, `uio_out[7:0]`, `uio_oe[7:0]` — 8 bidirectional pins (`uio_oe[i] = 1` drives `uio_out[i]`; `uio_oe[i] = 0` sets pin high-impedance so external pull-ups or peripherals can drive it—mandatory for I2C open-drain and multi-target SPI MISO).
  * `clk` (system clock), `rst_n` (active-low reset), `ena` (design enable).
  * **Voltage & External Hardware:** Digital pins only (`3.3V` I/O on the demo board; `1.2V` internal core supply). External pull-up resistors, transceivers, or level shifters are allowed on Pmod boards and must be documented.
* **Clocking & Timing:**
  * The demo board's RP2350 generates `clk` from a `12 MHz` crystal via a `120 MHz` PLL with integer dividers (50% duty cycle, negligible jitter). **`60 MHz`** ($120\,\text{MHz} / 2$) is confirmed supported by Tiny Tapeout.
  * Pre-silicon I/O estimates: **~10 ns** round-trip delay through pads + mux; **~66 MHz** max output toggle frequency.
  * Custom timing constraints can be supplied via a custom `.sdc` file in `config.json` (remember: a custom `.sdc` completely replaces Tiny Tapeout's default constraints, so it must define all clock and I/O delays).
* **Critical ASIC Operational Rules:**
  1. **No Implicit Zero Power-Up:** ASIC flip-flops wake up in unknown (`X`) states. Every state register, counter, and pointer must reset deterministically via `rst_n`.
  2. **State Loss on Deselection:** When deselected on the Tiny Tapeout mux, the design is powered down and loses all register/SRAM contents. The chip must provide a fast, clean **Program Loader** (e.g., SPI-slave or parallel-strobe loader mode) to reload firmware after power-up/reset.
  3. **Gate-Level Simulation & Local Hardening:** Gate-level simulation (`make -B GATES=yes`) is strongly recommended. If a dense `8x4` build exceeds GitHub Actions' 6-hour limit, harden locally on Ubuntu using Docker + LibreLane (`PDK=ihp-sg13cmos5l`) and submit via Tiny Tapeout's custom GDS action (`ttihp27a`).

---

## 4. Official Links & Reference Repositories
* **Jane Street Official Competition Post & Sign-Up:** [Can you design a chip? Announcing the protocol emulator ASIC](https://blog.janestreet.com/protocol-emulator-asic-competition/)
* **Tiny Tapeout Competition Hub:** [Protocol Emulator ASIC Competition](https://tinytapeout.com/competitions/jane-street-tt-protocol-emulator/)
* **Starter Verilog Template (`main` branch = CMOS5L):** [TinyTapeout/ttihp-verilog-template](https://github.com/TinyTapeout/ttihp-verilog-template)
* **IHP CMOS5L SRAM Macro Example (`256x16`):** [TinyTapeout/ttihp-cmos5l-sram-example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example)
* **Community Discord (`#competitions`, `#verification`, `#github-actions`):** [Tiny Tapeout Discord](https://tinytapeout.com/discord)
* **Testing & `cocotb` Guide:** [Tiny Tapeout — Testing Your Design](https://tinytapeout.com/hdl/testing/)
* **Recommended Pmod Pinouts (UART, SPI, I2C):** [Tiny Tapeout — Common Pinouts](https://tinytapeout.com/specs/pinouts/)
* **Local Chip Hardening (Docker + LibreLane):** [Hardening Tiny Tapeout Projects Locally](https://tinytapeout.com/guides/local-hardening/)
* **Tiny Tapeout Technical FAQ (Clocking, Area, Custom `.sdc`):** [Tiny Tapeout FAQ](https://tinytapeout.com/faq/)
* **OSS CAD Suite Releases (Simulators & Synthesis):** [YosysHQ OSS CAD Suite Releases](https://github.com/YosysHQ/oss-cad-suite-build/releases)
* **Fast Modern Waveform Viewer:** [Surfer Waveform Viewer (GitLab)](https://gitlab.com/surfer-project/surfer)
* **Public Open-Source Competitor Example (for architectural inspiration):** [mrnathanhumphrey-droid/protocol-emulator-asic](https://github.com/mrnathanhumphrey-droid/protocol-emulator-asic)

---

## 5. Repository Layout
* `info.yaml` — Project metadata, `tiles: "8x4"`, `top_module: "tt_um_digant08_protocol_emulator"`, `source_files` list, and pinout documentation.
* `src/` — Synthesizable Verilog RTL (`src/project.v` plus submodules added to both `info.yaml` and `test/Makefile`).
* `test/tb.v` & `test/test.py` — Verilog test harness and Python `cocotb` test suite (run via `cd test && make`; outputs `test/tb.vcd`).
* `tools/` — Software toolchain (`tools/asm.py` assembler, golden simulator, and helper scripts).
* `examples/` — Human-readable assembly programs (`.asm`) for every supported protocol.
* `docs/info.md` & `README.md` — Complete technical write-up, architecture diagrams, ISA specification, pinouts, verification results, and AI disclosure.
* `.github/workflows/` — Automated CI for `test` (RTL sim), `gds` (synthesis + place-and-route + gate-level test + DRC/LVS), and `docs` (doc validation + 3D chip viewer).

---

## 6. Complete 6-Week Engineering Roadmap (Dec 4, 2026 – Jan 18, 2027)

| Phase | Target Dates | Core Deliverable | Exit Verification Gate |
| :--- | :--- | :--- | :--- |
| **Phase 1: Warm-Up RTL** | Dec 4 – Dec 7 | Hand-coded UART TX in `src/project.v` to master Tiny Tapeout I/O & `rst_n`. | Local `make` passes (`PASS=1 FAIL=0`), waveform verified in GTKWave/Surfer, GitHub CI green. |
| **Phase 2: ISA & Architecture** | Dec 8 – Dec 13 | Written ISA spec, register map, pin crossbar (`uio_oe`), program loader spec, and memory choice (FF array vs. IHP SRAM). | Cycle-accurate Python golden simulator proves UART, SPI, and I2C sequences before writing core RTL. |
| **Phase 3: Programmable Core** | Dec 14 – Dec 23 | Modular synchronous Verilog (`sync_in.v`, `prog_loader.v`, `exec_lane.v`, `pin_crossbar.v`, `project.v`). | Unit `cocotb` tests verify every opcode, branch/loop, `uio_oe` open-drain toggle, and reload cycle. |
| **Phase 4: Toolchain & Base Protocols** | Dec 24 – Jan 2 | Two-pass Python assembler (`tools/asm.py`) + firmware for **UART (TX/RX)**, **SPI (Modes 0–3)**, and **I2C (Master with open-drain & clock stretch)**. | `asm.py` compiles `.asm` files, loads binary into simulated chip, and passes full protocol bus monitors. |
| **Phase 5: Stretch Protocols & Early GDS** | Jan 3 – Jan 10 | 1–2 stretch protocols without touching RTL (e.g., **1-Wire**, **WS2812B**, **PS/2**, **JTAG**) + optional 2nd execution lane + first full GDS harden. | Clean GDS layout inside `8x4` tiles with positive setup/hold slack at target clock (e.g., 50–60 MHz). |
| **Phase 6: Gate-Level Sim & Submission** | Jan 11 – Jan 18 | Gate-level verification (`make -B GATES=yes`), polished `docs/info.md` + `README.md`, public repo audit, and final Jane Street submission. | All gate-level tests pass with zero `X`-propagation bugs; GitHub `gds`, `test`, and `docs` all green. |

### Detailed Phase Checklist

#### Phase 1: Warm-Up UART Transmitter (Dec 4 – Dec 7)
1. Implement a single-clock, parameterized UART TX in `src/project.v` (`ui_in[7:0]` = data byte, `uio_in[0]` = send strobe, `uo_out[0]` = TX line, `uo_out[1]` = busy flag; 1 start bit, 8 data bits LSB-first, 1 stop bit).
2. Write a `cocotb` test in `test/test.py` sending multiple bytes and asserting exact bit durations at the target clock.
3. Open `test/tb.vcd` in GTKWave/Surfer and visually trace `rst_n`, state transitions, baud counter, and `uo_out[0]`.

#### Phase 2: Architecture & Custom ISA Design (Dec 8 – Dec 13)
1. **Study RP2040 PIO concepts** (side-set pins, shift registers, deterministic delays, wait-on-pin) and design a minimal orthogonal 16-bit ISA (~8–12 instructions):
   * `SET_OUT` / `SET_DIR` (drive outputs + toggle `uio_oe` for I2C open-drain)
   * `DELAY` (stall $N$ cycles with zero jitter)
   * `SHIFT_OUT` / `SHIFT_IN` (shift 1–8 bits MSB/LSB-first with optional side-set clock toggle)
   * `WAIT_PIN` (stall until a synchronized input pin matches `0`/`1` or edge, with optional timeout)
   * `JMP` / `LOOP` (conditional branches on pin state, loop counter, or FIFO flags)
2. **Choose memory & lane count:** Compare flip-flop instruction memory (simpler, single-cycle) vs. IHP `256x16` SRAM macro (deeper program memory), and check whether 2 independent execution lanes fit cleanly inside `8x4` tiles (great for full-duplex UART TX + RX).
3. **Define the Program Loader:** Specify exact pin mapping during `load_en = 1` so the RP2350 host can reload programs cleanly after every reset/selection.
4. **Build a Python Golden Model** that simulates your ISA cycle-by-cycle and proves UART, SPI, and I2C programs before writing RTL.

#### Phase 3: Programmable Core RTL (Dec 14 – Dec 23)
1. `src/sync_in.v` — 2-FF synchronizers and edge detectors on all external input pins (`ui_in`, `uio_in`).
2. `src/prog_loader.v` — Reloads instruction memory and config registers after `rst_n`.
3. `src/exec_lane.v` — PC, instruction decode, delay counter, TX/RX shift registers, hardware loop counter, and branch logic.
4. `src/pin_crossbar.v` — Maps lane outputs, side-set pins, and open-drain `uio_oe` enables to chip pins (following Tiny Tapeout recommended Pmod pinouts where practical).
5. `src/project.v` — Top-level wrapper (`tt_um_digant08_protocol_emulator`), strictly synchronous on `posedge clk` with active-low `rst_n`.

#### Phase 4: Python Assembler & Base Protocols (Dec 24 – Jan 2)
1. Build `tools/asm.py` (two-pass assembler supporting labels, comments, pin aliases, and baud/delay macros).
2. Write and verify `examples/uart_tx_rx.asm`, `examples/spi_master.asm` (Modes 0–3), and `examples/i2c_master.asm` (START, 7-bit address, open-drain ACK/NACK, clock stretching, STOP) against independent `cocotb` protocol monitors.

#### Phase 5: Stretch Protocols & Early Place-and-Route (Jan 3 – Jan 10)
1. Write firmware + `cocotb` tests for 1–2 stretch protocols (e.g., **Dallas 1-Wire**, **WS2812B**, **PS/2**, or **JTAG**) with zero Verilog changes.
2. Run the full GDS flow (GitHub Actions `gds` or local Docker + LibreLane on Ubuntu), inspect Yosys cell counts and OpenSTA timing slack at 50–60 MHz, and pipeline any critical combinational paths.

#### Phase 6: Gate-Level Verification & Final Write-Up (Jan 11 – Jan 18)
1. Run the entire `cocotb` regression suite on the synthesized gate-level netlist (`make -B GATES=yes`).
2. Write a thorough, visual `docs/info.md` and `README.md` (block diagrams, ISA table, pinout table, assembler guide, waveform screenshots, area/frequency numbers, verification summary, and AI disclosure).
3. Confirm repository is **Public**, all GitHub checks (`gds`, `test`, `docs`) are green, and submit before **January 18, 2027, 11:59 PM AoE**.

---

## 7. Instructions for Any Collaborating AI Assistant
* Start from the user's current phase (default: **Phase 1: Warm-Up UART Transmitter** unless specified otherwise).
* Guide incrementally—explain trade-offs (timing, open-drain `uio_oe`, metastability, area) and let the user understand and own every module rather than dumping an entire finished chip at once.
* Keep all terminal commands strictly for **Ubuntu Linux** (`~/tt-protocol-emulator`, `~/oss-cad-suite/bin`, `~/tt-venv`).