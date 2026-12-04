# Complete Basic-to-Advanced Learning Guide & Best Resources

This curriculum covers every hardware, software, protocol, and ASIC concept needed to design and tape out your **Jane Street × Tiny Tapeout Protocol Emulator ASIC** (`tt_um_digant08_protocol_emulator`) from zero assumptions. For every module, you will see **what** to learn, **why** it matters, **where** you will use it, and the **best** curated videos and documentation.

---

## Quick Study Order (Do Not Try to Learn Everything on Day 1)
* **Week 1 (Phase 1 — Warm-Up UART TX):** Study **Module 0**, **Module 1**, **Module 2**, **Module 4.1–4.3**, and **Module 6.1**.
* **Week 2 (Phase 2 — ISA & Architecture):** Study **Module 3**, **Module 5**, and **Module 6.2–6.3** (SPI & I2C).
* **Weeks 3–4 (Phases 3–4 — Core RTL & Assembler):** Apply **Module 2–6** and build the two-pass assembler in **Module 4.4**.
* **Weeks 5–6 (Phases 5–6 — Stretch Protocols, Timing & GDS):** Study **Module 6.4** and **Module 7**.

---

## Module 0: Linux CLI, Virtual Environments, `make` & Git *(Needed: Phases 1–6)*

### What to Learn
* **Linux Shell & `PATH`:** Navigating folders (`cd`, `ls`, `mkdir`, `cp`, `grep`), inspecting environment variables (`echo $PATH`), and keeping `~/oss-cad-suite/bin` in `~/.bashrc`.
* **Python Virtual Environments (`venv`):** Activating `source ~/tt-venv/bin/activate` in every new terminal so `cocotb` and `pytest` are available without breaking Ubuntu's system Python.
* **`Makefile` Automation:** Running `make` (incremental build), `make -B` (clean rebuild), and `make -B GATES=yes` (gate-level netlist test) inside `test/`.
* **Git Checkpoints:** Clean incremental workflow (`git status`, `git diff`, `git add`, `git commit -m "..."`, `git push`).

### Why It Is Needed & Where It Is Used
* **Why:** Tiny Tapeout's simulation and hardening scripts run on Unix shells and invoke `iverilog`, `yosys`, `cocotb`, and `pytest` automatically. Missing `PATH` or `venv` activation causes immediate build errors.
* **Where:** Every single day inside `~/tt-protocol-emulator/` across **Phases 1–6**.

### Best Learning Material
* **Best Course (Free Notes + Exercises):** [MIT Missing Semester — Course Overview & Introduction to the Shell](https://missing.csail.mit.edu/2026/course-shell/)
* **Best Video (Linux Shell):** [MIT Missing Semester — Lecture 1: Introduction to the Shell (YouTube)](https://www.youtube.com/watch?v=MSgoeuMqUmU)
* **Best Video (Git — 1 Hour):** [Programming with Mosh — Git Tutorial for Beginners (YouTube)](https://www.youtube.com/watch?v=8JJ101D3knE)
* **Best Video (Git — Concise 30 min):** [Learn Linux TV — Git Essentials (YouTube)](https://www.youtube.com/watch?v=u1Zvkqjx0Ik)

---

## Module 1: Number Systems, Bitwise Math & Digital Logic Foundations *(Needed: Phases 1–3)*

### What to Learn
* **Binary & Hexadecimal:** Grouping 4 bits per hex digit (`4'b1010` = `4'hA`, `8'hFF`, `16'h3A04`).
* **Bitwise Operations (Identical in Verilog & Python):**
  * `&` (AND mask), `|` (OR set bit), `^` (XOR toggle/parity), `~` (NOT invert), `<<` / `>>` (bit shifts).
* **Combinational vs. Sequential Hardware:**
  * *Combinational* (AND/OR/XOR, multiplexers, adders): No memory; output follows input after a small gate delay.
  * *Sequential* (D Flip-Flops): Stores 1 bit; captures input `D` strictly on the rising edge of `clk`.
* **Why ASIC Flip-Flops Power Up as `X`:** Unlike FPGAs that initialize registers to `0`, real silicon transistors wake up in unknown states (`X`). Unreset counters stay `X` forever (`X + 1 = X`).

### Why It Is Needed & Where It Is Used
* **Why:** Bitwise math packs and unpacks opcodes, pin numbers, and cycle counts inside your 16-bit instructions; understanding flip-flops vs. combinational gates prevents un-synthesizable hardware bugs.
* **Where:** **Phase 1** (`rst_n` resets & counters), **Phase 2** (ISA bit encoding), **Phase 3** (instruction decoder), and **Phase 4** (Python assembler).

### Best Learning Material
* **Best Interactive Practice (Mandatory — #1 Resource):** [HDLBits — Verilog & Digital Logic Problem Set](https://hdlbits.01xz.net/wiki/Main_Page) *(Start with "Getting Started", "Basics", "Vectors", and "Procedures")*
* **Best Video (Bitwise Math):** [Gate Smashers — Bitwise Operators Explained (YouTube)](https://www.youtube.com/watch?v=Yk3Jwm5YuFs)

---

## Module 2: Synthesizable Verilog RTL *(Needed: Phases 1, 3, 5)*

### What to Learn
* **Core Syntax:** `module` ports, `wire` (`assign`) vs. `reg`, bit-slicing (`instr[15:12]`), and concatenation (`{a, b}`).
* **Blocking (`=`) vs. Non-Blocking (`<=`) Rule:**
  * Inside `always @(posedge clk)` $\rightarrow$ **Always use `<=`** (models simultaneous flip-flop updates).
  * Inside `always @(*)` $\rightarrow$ **Always use `=`** (models immediate combinational wiring).
* **Preventing Accidental Latches:** Always assign default values at the top of `always @(*)` blocks so every `if`/`case` branch drives every output—otherwise Yosys infers level-sensitive latches that break ASIC timing.
* **Essential Reusable Patterns:**
  * Parameterized **baud/delay down-counters** generating 1-cycle `tick` pulses.
  * **Shift registers** (LSB-first for UART, MSB-first for SPI/I2C).
  * Clean **Finite State Machines (FSMs)** using `localparam` states.

### Why It Is Needed & Where It Is Used
* **Why:** Simulation-only Verilog fails synthesis. Writing clean, latch-free, single-clock RTL ensures your Verilog maps cleanly to IHP 130nm standard cells without simulation-vs-silicon mismatches.
* **Where:** **Phase 1** (`src/project.v` warm-up UART TX) and **Phase 3** (`src/exec_lane.v`, `src/prog_loader.v`, `src/pin_crossbar.v`).

### Best Learning Material
* **Best Hands-On Practice:** [HDLBits — Circuits: Counters, Shift Registers & Finite State Machines](https://hdlbits.01xz.net/wiki/Main_Page)
* **Best Written Beginner Guide:** [Nandland — Introduction to Verilog with Code Examples](https://nandland.com/introduction-to-verilog-for-beginners-with-code-examples/)
* **Best Written UART Step-by-Step Guide (Direct Help for Phase 1):**
  * [Nandland — Project 8: UART Transmitter in Verilog](https://nandland.com/project-8-uart-part-2-transmit-data-to-computer/)
  * [Nandland — Project 7: UART Receiver in Verilog](https://nandland.com/project-7-uart-part-1-receive-data-from-computer/)
* **Best Video (Complete Verilog Crash Course — 1 Hour):** [Explore VLSI — Mastering Verilog in 1 Hour (YouTube)](https://www.youtube.com/watch?v=YUB-OyGr1oA)
* **Best Video (Synthesizable Verilog FSMs):** [Adi Teman — Verilog FSM Implementation (YouTube)](https://www.youtube.com/watch?v=cufH5IEM98g)
* **Best Video (UART in Verilog):** [Nandland — Project 7: UART Receiver Walkthrough (YouTube)](https://www.youtube.com/watch?v=Vh0KdoXaVgU)

---

## Module 3: Tiny Tapeout & IHP 130nm ASIC Fundamentals *(Needed: Phases 1, 2, 3, 5)*

### What to Learn
* **Split Bidirectional Pins (No `inout` Tristates):** Inside a Tiny Tapeout macro, each bidirectional pin `uio[i]` is split into `uio_in[i]`, `uio_out[i]`, and `uio_oe[i]` (`1` = drive output, `0` = high-impedance input for external pull-ups).
* **Single-Clock Rule & 2-Flip-Flop Synchronizers:** Never trigger flip-flops on `posedge spi_sclk` or external pins. Run every flip-flop on `posedge clk`, and pass every external input through two back-to-back flip-flops (`s0 <= raw; s1 <= s0;`) to eliminate metastability.
* **Power-Down State Loss & Program Reloading:** Tiny Tapeout powers down unselected projects, erasing all registers and SRAM. Your chip must cleanly reload firmware after `rst_n` via a dedicated loader interface.
* **`8x4` Area & IHP SRAM Trade-Offs:** Comparing flip-flop register files (fast, single-cycle, larger per bit) vs. the IHP `RM_IHPSG13_1P_256x16` SRAM macro (compact, requires registered inputs and 1-cycle read latency).

### Why It Is Needed & Where It Is Used
* **Why:** Ignoring open-drain `uio_oe` breaks I2C; skipping 2-FF synchronizers causes random silicon failures on asynchronous UART/I2C inputs; forgetting power-down reload makes the chip unusable on the real demo board.
* **Where:** **Phase 2** (architecture & memory plan), **Phase 3** (`src/sync_in.v`, `src/prog_loader.v`, `src/pin_crossbar.v`), and **Phase 5** (SRAM & area closure).

### Best Learning Material
* **Best Official End-to-End Video (57 min):** [Efabless — Build Your First Chip with Tiny Tapeout Webinar (YouTube)](https://www.youtube.com/watch?v=UVZK-kmN7wc)
* **Best Quick Overview (3 min):** [Zero To ASIC Course — Tiny Tapeout Overview (YouTube)](https://www.youtube.com/watch?v=qVWq_XZko-M)
* **Best Video (Metastability & 2-FF Synchronizers):** [DigiKey — Intro to FPGA Part 10: Metastability & Clock Domain Crossing (YouTube)](https://www.youtube.com/watch?v=dXU1py-Od1g)
* **Best Short Recap (3 min):** [Karthik Vippala — Two-Flop Synchronizers (YouTube)](https://www.youtube.com/watch?v=RWh5sKgAuj0)
* **Best Official Reference Docs:**
  * [Tiny Tapeout Recommended Pmod Pinouts](https://tinytapeout.com/specs/pinouts/)
  * [Tiny Tapeout IHP CMOS5L SRAM Macro Example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example)
  * [Tiny Tapeout Technical FAQ](https://tinytapeout.com/faq/)

---

## Module 4: Python, `cocotb` Verification, Waveforms & Assembler Design *(Needed: Phases 1–6)*

### What to Learn
* **Core Python Essentials:** Strings (`.split()`, `.strip()`), lists, dictionaries, functions, file I/O, hex formatting (`f"{val:04x}"`), and bitwise packing (`(op << 12) | imm`).
* **Python `cocotb` Hardware Verification:** Writing `@cocotb.test()` async functions using `Clock(...)`, `await ClockCycles(dut.clk, N)`, `await RisingEdge(dut.clk)`, driving `dut.ui_in.value`, checking `dut.uo_out.value`, and writing protocol bus monitors (UART/SPI/I2C checkers).
* **Waveform Debugging:** Opening `test/tb.vcd` in **GTKWave** or **Surfer** to trace internal state machines, PC addresses, shift registers, and pin edges cycle-by-cycle.
* **Two-Pass Assembler (`tools/asm.py`):**
  * *Pass 1:* Strip comments, record label line addresses in a dictionary (`labels["loop"] = 4`).
  * *Pass 2:* Encode each instruction mnemonic and operand into binary/hex machine words using `labels`.

### Why It Is Needed & Where It Is Used
* **Why:** Python drives your entire automated test suite (`test/test.py`), your golden simulator (Phase 2), and the mandatory user-facing assembler (`tools/asm.py`) required by Jane Street.
* **Where:** **Phases 1–6** (`test/test.py`, `tools/asm.py`, and waveform debugging).

### Best Learning Material
* **Best Official Testing Guide (Start Here):** [Tiny Tapeout — Testing Your Design with `cocotb` & GTKWave](https://tinytapeout.com/hdl/testing/)
* **Best Official `cocotb` Reference:** [cocotb Documentation — Library Reference](https://docs.cocotb.org/en/stable/library_reference.html)
* **Best Official Python Docs:** [Python.org Official Documentation](https://www.python.org/doc/)
* **Best Video (`cocotb` Verification — 25 min):** [Munsif M. Ahmad — `cocotb` and Python for RTL Verification (YouTube)](https://www.youtube.com/watch?v=VltrkclMebk)
* **Best Video (`cocotb` Beginner Walkthrough — 28 min):** [AsicGuru Ventures — Cocotb Tutorial for Beginners (YouTube)](https://www.youtube.com/watch?v=hO82L_kPCLE)
* **Best Waveform Viewer (Faster than GTKWave):** [Surfer Waveform Viewer (GitLab)](https://gitlab.com/surfer-project/surfer)

---

## Module 5: Computer Architecture & Programmable I/O (ISA Design) *(Needed: Phases 2–3)*

### What to Learn
* **Fetch–Decode–Execute Loop:** Program Counter (`PC`), instruction memory, combinational instruction decoder, and deterministic execution datapath.
* **Why Programmable I/O (RP2040 PIO Style) Beats a General-Purpose CPU:**
  * A tiny specialized protocol sequencer uses far less silicon area than a full RISC-V CPU while giving **exact, zero-jitter, single-cycle pin control**.
  * Key superpowers to understand and adapt:
    * **Side-set pins:** Toggle a clock pin (`SCLK`/`SCL`) on the exact same cycle as shifting data.
    * **Cycle-exact `DELAY`:** Wait $N$ cycles inline without wasting loop instructions.
    * **`WAIT_PIN`:** Hardware stall on a synchronized pin level/edge (handles UART start bits and I2C clock stretching cleanly).
    * **Multi-lane concurrency:** Running 2 small independent lanes inside `8x4` tiles (e.g., simultaneous full-duplex UART TX + RX).

### Why It Is Needed & Where It Is Used
* **Why:** This is the heart of the entire competition—designing a small, clean instruction set that lets someone program a brand-new protocol after your chip comes back from the foundry.
* **Where:** **Phase 2** (paper ISA spec + Python golden simulator) and **Phase 3** (`src/exec_lane.v`).

### Best Learning Material
* **Best Architecture Video (Must-Watch — 17 min):** [stacksmashing — In-depth: Raspberry Pi Pico's PIO (Programmable I/O) (YouTube)](https://www.youtube.com/watch?v=yYnQYF_Xa8g)
* **Best Visual PIO Example (Shows UART TX on a PIO State Machine — 8 min):** [Tobias Sung — Raspberry Pi Pico PIO: A Visual Explanation (UART TX) (YouTube)](https://www.youtube.com/watch?v=iynYiE6B01w)
* **Best Practical Walkthrough (15 min):** [DigiKey — Intro to RP2040 Part 3: How to Use PIO (YouTube)](https://www.youtube.com/watch?v=JSis2NU65w8)
* **Best Short Intro (5 min):** [Raspberry Pi — What is PIO? (YouTube)](https://www.youtube.com/watch?v=ODlB05xMg04)
* **Best Written Technical Specification (Gold Standard):** [RP2040 Datasheet PDF — Read Chapter 3: PIO](https://pip.raspberrypi.com/documents/RP-008371-DS-rp2040-datasheet.pdf)

---

## Module 6: Wire-Level Serial Protocols (Base + Stretch) *(Needed: Phases 1, 2, 4, 5)*

### What to Learn
* **6.1 UART (Asynchronous):** Idle High (`1`) $\rightarrow$ Start (`0`) $\rightarrow$ 8 Data bits (**LSB-first**) $\rightarrow$ Stop (`1`). Bit width $= \lfloor f_{\text{clk}} / \text{Baud} \rfloor$ (e.g., $\lfloor 60{,}000{,}000 / 115{,}200 \rfloor = 520$ cycles). RX samples at $0.5\times$ bit period after falling start edge, then every $1.0\times$ bit period.
* **6.2 SPI (Synchronous Full-Duplex):** `CS_n`, `SCLK`, `MOSI`, `MISO` (typically **MSB-first**). Master all 4 modes: `CPOL` (clock idle `0` or `1`) and `CPHA` (sample on leading `0` or trailing `1` edge).
* **6.3 I2C (Open-Drain Bidirectional):** `SDA` and `SCL` with external pull-ups. Drive `0` via `uio_out = 0, uio_oe = 1`; release to `1` via `uio_oe = 0`. Must support `START`, 7-bit address + R/W, 9th-bit `ACK/NACK`, **clock stretching** (checking `uio_in` on `SCL`), and `STOP`.
* **6.4 Stretch Protocols (Pick 1–2 in Phase 5):**
  * **Dallas 1-Wire:** Single open-drain wire, $480\,\mu\text{s}$ reset pulse, presence detect, $15\,\mu\text{s}$/$60\,\mu\text{s}$ bit slots.
  * **WS2812B (NeoPixel):** Single wire at $800\,\text{kHz}$ (`0`-bit $\approx 400\,\text{ns}$ High / $850\,\text{ns}$ Low; `1`-bit $\approx 800\,\text{ns}$ High / $450\,\text{ns}$ Low).
  * **PS/2 or JTAG:** Clocked serial framing with parity or TAP state machines.

### Why It Is Needed & Where It Is Used
* **Why:** You cannot design an instruction set or write protocol firmware and `cocotb` bus checkers unless you know exact wire transitions down to the single bit and clock edge.
* **Where:** **Phase 1** (UART TX), **Phase 2** (ISA verification), **Phase 4** (UART/SPI/I2C firmware), and **Phase 5** (stretch protocols).

### Best Learning Material
* **Best All-in-One Overview (12 min):** [Electronoobs — Serial Communications Explained: UART, I2C, and SPI (YouTube)](https://www.youtube.com/watch?v=IyGwvGzrqp8)
* **Best UART Deep Dive (6 min):** [Rohde & Schwarz — Understanding UART (YouTube)](https://www.youtube.com/watch?v=sTHckUyxwp8)
* **Best SPI Deep Dive (33 min — Outstanding Hardware Detail):** [Ben Eater — SPI: The Serial Peripheral Interface (YouTube)](https://www.youtube.com/watch?v=MCi7dCBhVpQ)
* **Best I2C Deep Dive (11 min — Covers Open-Drain, ACK & Clock Stretching):** [Rohde & Schwarz — Understanding I2C (YouTube)](https://www.youtube.com/watch?v=CAvawEcxoPU)

---

## Module 7: Advanced ASIC Flow — Synthesis, Timing Closure & Gate-Level Sim *(Needed: Phases 5–6)*

### What to Learn
* **Yosys Logic Synthesis & Area Reports:** Reading mapped cell counts and tile utilization percentage to stay comfortably within `8x4` tiles (~32K cells, `< 80%` density for routing).
* **Static Timing Analysis (STA — Setup & Hold Time):** Ensuring the longest combinational path between flip-flops fits inside one clock period ($T_{\text{clk}} = 16.67\,\text{ns}$ at $60\,\text{MHz}$). Fixing negative setup slack by adding a pipeline register or lowering `CLOCK_PERIOD`.
* **Custom `.sdc` Constraints:** Optional timing constraint configuration via `config.json` (remembering it replaces Tiny Tapeout's default `.sdc` completely).
* **Gate-Level Simulation (`make -B GATES=yes`):** Running your `cocotb` tests on the post-synthesis standard-cell netlist (`test/gate_level_netlist.v`) to catch `X`-propagation and reset bugs.
* **Local Hardening on Ubuntu:** Running Docker + LibreLane (`PDK=ihp-sg13cmos5l`) locally if cloud GitHub Actions approaches its 6-hour limit.

### Why It Is Needed & Where It Is Used
* **Why:** A chip that passes RTL simulation can still fail physical placement, violate timing at 60 MHz, or lock up from uninitialized standard-cell flip-flops on real silicon.
* **Where:** **Phase 5** (first GDS harden & STA check) and **Phase 6** (mandatory gate-level verification before submitting).

### Best Learning Material
* **Best Video (Setup & Hold Time — Crystal Clear, 9 min):** [Yash Jain — WHY SETUP AND HOLD TIMES EXIST? | Static Timing Analysis (YouTube)](https://www.youtube.com/watch?v=Km-uej4xrR4)
* **Best Video (Inspecting Real ASIC Layout in OpenROAD — 30 min):** [Zero To ASIC Course — Using the OpenROAD GUI to Inspect Your ASIC Designs (YouTube)](https://www.youtube.com/watch?v=NuFJLy9ywVg)
* **Best Official Local Hardening Guide (IHP SG13CMOS5L + LibreLane):** [Hardening Tiny Tapeout Projects Locally](https://tinytapeout.com/guides/local-hardening/)
* **Best Official Gate-Level Testing Guide:** [Tiny Tapeout — Gate Level Testing](https://tinytapeout.com/hdl/testing/)