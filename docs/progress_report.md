# Sequencer (`src/seq.v`) Build & Verification Progress Report

## Stage 0 — Golden Model Audit (Read-Only)

Audited [model/emulator.py](../model/emulator.py), [docs/isa_v1_1.md](isa_v1_1.md), and existing RTL submodules (`decode.v`, `prescaler.v`, `sync2.v`, `fifo8x8.v`, `imem.v`) prior to writing `src/seq.v`.

### Answers to Stage 0 Questions (with quoted model code)

* **a) Order inside a tick (`delay_left > 0`):**
  ```python
  def _tick(self):
      if self.delay_left > 0:
          self.delay_left -= 1
          return
  ```
  When `delay_left > 0`, `_tick()` decrements `delay_left` by 1 and returns immediately — no IMEM fetch, no instruction execution, no side-set, and no PC change.

* **b) `SET` semantics (`tgt`, `pid`, `od_mask`):**
  ```python
  if op == OP_SET:
      tgt, val, pid = (opr >> 7) & 1, (opr >> 6) & 1, opr & 15
      if tgt == 0:
          self._write_pin(pid, val)
      elif pid < 8 and not (self.od_mask >> pid) & 1:
          self.oe = (self.oe & ~(1 << pid) & 0xFF) | (val << pid)
      self._advance()
  ```
  With `_write_pin`:
  ```python
  def _write_pin(self, pid, v):
      if pid < 8:
          self.pin_val = (self.pin_val & ~(1 << pid) & 0xFF) | (v << pid)
      elif pid < 12:
          b = pid - 8
          self.pout = (self.pout & ~(1 << b) & 0xF) | (v << b)
      # 12..15: no-op
  ```
  `tgt == 0` drives `pin_val[pid]` (`0..7`), `pout[pid-8]` (`8..11`), or nothing (`12..15`). `tgt == 1` updates `oe[pid]` only for `pid < 8` when `od_mask[pid] == 0`. `Emulator.pin_val`, `Emulator.oe`, and `Emulator.pout` hold the raw (pre-open-drain) values matching `seq.v`'s `io_val`, `io_oe`, and `pout` outputs; open-drain pin mapping lives in properties `io_out` / `io_oe`.

* **c) Side-set:**
  ```python
  # side-set: applied on every evaluation (stall ticks and every OUT/IN bit),
  # after the main effect, so it wins on a pin conflict.
  if side_en:
      base = (self.side_cfg >> 4) & 15
      for i in range(n_side):
          self._write_pin(base + i, (side_val >> i) & 1)
  ```
  Applied after the instruction's main effect on **every** `_tick()` evaluation (unless `delay_left > 0`), including stall ticks and every individual bit of multi-bit `OUT`/`IN`. Overwrites pin values (`_write_pin` ignores `base + i >= 12`), does not alter `oe`, and wins on pin conflicts.

* **d) Delay (`1 + delay` ticks):**
  ```python
  if not stall:
      self.delay_left = dly
  ```
  `delay_left` is loaded with `dly` whenever `stall == False`. For single-cycle instructions (`SET`, `JMPA`, `JMPB`, `MOV X/Y`, `NOP`) and completing `WAIT`/`pull`/`push`, the instruction executes on 1 tick and waits `dly` ticks (`1 + dly` total). For multi-bit `OUT`/`IN`, `stall` is `False` on every bit, so each bit takes `1 + dly` ticks (`n * (1 + dly)` total).

* **e) `OUT` and `IN` multi-bit shifting:**
  ```python
  elif op in (OP_OUT, OP_IN):
      pid, msb, n = opr >> 4, (opr >> 3) & 1, (opr & 7) + 1
      if op == OP_OUT:
          if msb:
              bit, self.osr = (self.osr >> 7) & 1, (self.osr << 1) & 0xFF
          else:
              bit, self.osr = self.osr & 1, self.osr >> 1
          if pid == DEST_X:
              if self.bit_idx == 0:          # clear dest once at start of OUT
                  self.x = 0
              self.x = self._shift_in(self.x, bit, msb)
          elif pid == DEST_Y:
              if self.bit_idx == 0:
                  self.y = 0
              self.y = self._shift_in(self.y, bit, msb)
          else:
              self._write_pin(pid, bit)      # 12/15 = NULL (discard)
      else:
          self.isr = self._shift_in(self.isr, self._read_pin(pid), msb)
      self.bit_idx += 1
      if self.bit_idx == n:
          self.bit_idx = 0
          self._advance()
  ```
  where `_shift_in(reg, bit, msb)` is `((reg << 1) | bit) & 0xFF if msb else (reg >> 1) | (bit << 7)`, and `_read_pin(pid)` returns `(self.sync2 >> pid) & 1 if pid < 12 else 0`. `bit_idx` counts `0..n-1`; `PC` advances only when `bit_idx + 1 == n`. On `OUT`, MSB-first shifts `osr[7]` out and shifts `0` into `osr[0]`; LSB-first shifts `osr[0]` out and shifts `0` into `osr[7]`; after finishing, `osr` retains its shifted value. `OUT` to `X` (`13`) / `Y` (`14`) clears that register on `bit_idx == 0` before shifting in; `12`/`15` are discarded (`_write_pin` no-op). `IN` reads `0` for `pid >= 12` and shifts into `isr` without clearing `isr` first.

* **f) `WAIT`:**
  ```python
  elif op == OP_WAIT:
      level, pid = (opr >> 7) & 1, opr & 15
      if self._read_pin(pid) != level:
          stall = True
      else:
          self._advance()
  ```
  Stalls while `_read_pin(pid) != level` (no `PC` advance, `delay_left` not loaded, re-evaluates every tick, side-set still applies). On completion, `PC` advances and `delay_left <= dly`.

* **g) `JMPA` and `JMPB`:**
  ```python
  elif op == OP_JMPA:
      cond, target = (opr >> 6) & 3, opr & 63
      if cond == JA_ALWAYS:
          taken = True
      elif cond == JA_XDEC:
          taken, self.x = self.x != 0, (self.x - 1) & 0xFF
      elif cond == JA_YDEC:
          taken, self.y = self.y != 0, (self.y - 1) & 0xFF
      else:
          taken = len(self.tx) == 0
      if taken:
          self.pc = target
      else:
          self._advance()
  elif op == OP_JMPB:
      cond, target = (opr >> 6) & 3, opr & 63
      pinv = self._read_pin(self.ctrl & 15)
      taken = (pinv == 1, pinv == 0, self.x != 0, self.x == 0)[cond]
      if taken:
          self.pc = target
      else:
          self._advance()
  ```
  `X--`/`Y--` test `!= 0` before decrementing and always decrement `(reg - 1) & 0xFF` (wrapping `0 -> 255` even when not taken). `target` is 6 bits (`opr[5:0]`). Both taken and not-taken jumps load `delay_left <= dly` and apply side-set.

* **h) `MOV`:**
  ```python
  elif op == OP_MOV:
      sub, imm = (opr >> 6) & 3, opr & 63
      if sub == MOV_X:
          self.x = imm
      elif sub == MOV_Y:
          self.y = imm
      elif sub == MOV_PULL:
          if self.tx:
              self.osr = self.tx.popleft()
          else:
              stall = True
      else:
          if len(self.rx) < FIFO_DEPTH:
              self.rx.append(self.isr)
              self.isr = 0
          else:
              stall = True
      if not stall:
          self._advance()
  ```
  `imm` is 6 bits (`opr[5:0]`), zero-extended to 8 bits (`{2'b00, opr[5:0]}`). `pull` stalls if TX empty; on completion loads `osr` and pulses `tx_pop` in RTL. `push` stalls if RX full; on completion pushes `isr` (`rx_data = isr`), clears `isr = 0`, and pulses `rx_push` in RTL.

* **i) Opcode `111` (reserved):**
  ```python
  else:                               # 111 reserved: NOP
      self._advance()
  ```
  Executes as a 1-tick NOP (`pc <= pc + 1`), applying `delay` and side-set.

* **j) Registered outputs and priority order:**
  `Emulator.step()` executes `_tick()` on clock edges where `run_en` and `presc >= clk_div`; updated `pin_val`, `oe`, `pout`, `pc`, `x`, `y`, `osr`, `isr`, `bit_idx`, `delay_left` are visible right after `step()` returns (registered on `posedge clk`). `sync2, sync1 = sync1, raw` updates every clock edge regardless of `run_en` or `tick`. Priority in RTL: `!rst_n` / `soft_reset` > `run_en && tick` > hold.

* **k) Host FIFO operation timing & testbench alignment:**
  In RTL, `fifo8x8` writes on `posedge clk` (`wr_ok = wr_en && !full`) and pops on `posedge clk` (`rd_ok = rd_en && !empty`), while `tx_empty`/`tx_data`/`rx_full` are combinational. Thus `tx_pop` and `rx_push` from `seq.v` are **combinational** 1-clock pulses gated on `rst_n && !soft_reset && run_en && tick && (delay_left == 0)` and `!tx_empty` / `!rx_full` so `fifo8x8` updates on the exact same `posedge clk` as `osr`/`isr`/`pc` (no 1-cycle lag or stale flag on back-to-back instructions).
  **Test alignment:** Drive host FIFO stimulus (`host_tx_wr_en`, `host_rx_rd_en`) before `posedge clk` #`k`, record `was_tx_full = (len(e.tx) == 8)` and `was_rx_empty = (len(e.rx) == 0)` before `e.step()`, run `e.step()`, and then apply `if host_tx_wr_en and not was_tx_full: e.tx_push(data)` and `if host_rx_rd_en and not was_rx_empty: popped = e.rx_pop()` right after `e.step()`. Because `fifo8x8` drops writes when `full` and ignores reads when `empty`, this matches `Emulator` + `fifo8x8` identically on every clock, including simultaneous host + sequencer accesses.

### Comparison Against Stages 1–3 Assumptions
* **Contradictions found:** None. All assumptions in Stages 1–3 match `model/emulator.py`.
* **Small detail noted:** `seq.v` receives `run_en` already synchronized (`// already synchronized`), so unit tests driving `run_en` directly to `seq`/`prescaler` and `e.run_en` on the same clock match `Emulator` directly without 2-FF lag (while top-level `project.v` will pass external `ui_in[3]` `RUN_EN` through `sync2`).

## Stage 1 — `SET`, Delay, Side-Set, and `PC`

* **Commit:** `130fd7720904033bc48f0e197329ed00ed90e6fd` (`rtl: sequencer stage 1 (SET, delay, side-set) with model comparison`)
* **Files added/updated:** `src/seq.v`, `test/unit/Makefile`, `test/unit/tb_unit.v`, `test/unit/test_seq.py`, `docs/isa_v1_1.md`
* **Gate results:**
  * `verilator --lint-only -Wall -y src src/seq.v`: **0 warnings**
  * `make -B` in `test/unit/`: **`TESTS=34 PASS=34 FAIL=0 SKIP=0`** (28 existing + 6 Stage 1 tests; random comparison seeds `0x51a9e101`, `0x51a9e102`, `0x51a9e103`, 3,000 clocks each)
  * `tabbypy3 -m pytest tests_py -q`: **`31 passed in 0.02s`**
* **Tests added (`test/unit/test_seq.py`):**
  1. `test_seq_stage1_set_and_delays` — `SET` value on `IO0`/`IO7`/`POUT0`/`POUT3`/`12..15`, `SET oe` with `od_mask` blocking and `POUT` ignore, delays `0/1/5`, `clk_div` `0` & `3`.
  2. `test_seq_stage1_sideset_and_conflict` — Side-set `N=1,2,3`, bases `0,5,9,11` (pin `>=12` ignored), conflict win over `SET`, `side_en=0`.
  3. `test_seq_stage1_run_en_pause` — `run_en=0` freezes state/outputs and resumes cleanly.
  4. `test_seq_stage1_soft_reset` — `soft_reset` clears `pc`/`delay_left`/`io_val`/`io_oe`/`pout` while preserving IMEM and config.
  5. `test_seq_stage1_pc_wrap` — `PC` wraps `63 -> 0`.
  6. `test_seq_stage1_random_model_comparison` — `3 × 3000` clocks of random `{SET, NOP(111)}`, `side_cfg`, `od_mask`, `clk_div` `0..4`, `run_en` toggles compared cycle-for-cycle against `Emulator` (`pc`, `io_val`, `io_oe`, `pout`, and composed `io_out`/`io_oe`).
* **Inconsistencies noted:** None in RTL vs. model. (`tools/asm.py` forbids `.side_set 2 11` because `BASE + N > 12`, so the pin `>= 12` overflow test drives raw `side_cfg=0xB2` directly as a host SPI write would.)

## Stage 2 — `OUT` and `IN` (Opcodes `001`, `010`)

* **Commit:** `49cf429d12a29da76b338961570782590c9e1b1c` (`rtl: sequencer stage 2 (OUT, IN) with model comparison`)
* **Files updated:** `src/seq.v`, `test/unit/test_seq.py`
* **Gate results:**
  * `verilator --lint-only -Wall -y src src/seq.v`: **0 warnings**
  * `make -B` in `test/unit/`: **`TESTS=38 PASS=38 FAIL=0 SKIP=0`** (34 previous + 4 Stage 2 tests; random comparison seeds `0x51a9e201`, `0x51a9e202`, `0x51a9e203`, 3,000 clocks each)
  * `tabbypy3 -m pytest tests_py -q`: **`31 passed in 0.02s`**
* **Tests added (`test/unit/test_seq.py`):**
  1. `test_seq_stage2_out_all_dests_counts_dirs` — `OUT` across all destinations `0..15` (`0..7` IO, `8..11` POUT, `12`/`15` NULL, `13` X, `14` Y), counts `1..8`, `lsb`/`msb`, delays `0..3`, and `out x,1,lsb` -> `0x80` / `out y,1,msb` -> `0x01` (clearing pre-existing `X`/`Y` at `bit_idx==0`).
  2. `test_seq_stage2_in_all_srcs_counts_dirs` — `IN` across all sources `0..15` (`12..15` reading `0`), counts `1..8`, `lsb`/`msb`, delays `0..3`, random `pin_in`, and consecutive short `IN`s proving `ISR` does not clear before shifting.
  3. `test_seq_stage2_sideset_per_bit_and_soft_reset` — Multi-bit `OUT`/`IN` with `delay > 0` confirming `1+delay` ticks per bit, side-set applied on every bit evaluation (winning conflicts), `PC` advancing only on last bit, and `soft_reset` mid-`OUT` clearing `bit_idx`.
  4. `test_seq_stage2_random_model_comparison` — `3 × 3000` clocks of random `{SET, OUT, IN, NOP(111)}` compared every clock against `Emulator` (`pc`, `io_val`, `io_oe`, `pout`, `x`, `y`, `osr`, `isr`, `bit_idx`, `delay_left`).
* **Inconsistencies noted:** None in RTL vs. model. Because `MOV pull` is not yet implemented in Stage 2, the Stage 2 `OUT` tests initialize/refill `OSR` directly between clock edges (`dbg_osr` and `emu.osr`) at idle boundaries; Stage 3 will drive `OSR` via `TX FIFO` + `MOV pull`.

## Stage 3 — Full ISA (`WAIT`, `JMPA`, `MOV`, `JMPB`, FIFOs, `NOP 111`)

* **Commit:** `8708127aef243ed1b69f5945b031ffa00d9bf60b` (`rtl: sequencer stage 3 (full ISA) with full random model comparison`)
* **Files updated:** `src/seq.v`, `test/unit/tb_unit.v`, `test/unit/test_seq.py`
* **Gate results:**
  * `verilator --lint-only -Wall -y src src/seq.v`: **0 warnings**
  * `make -B` in `test/unit/`: **`TESTS=42 PASS=42 FAIL=0 SKIP=0`** (38 previous + 4 Stage 3 tests; full-ISA random comparison seeds `0x51a9e300`..`0x51a9e313`, 20 × 3,000 = 60,000 clocks)
  * `tabbypy3 -m pytest tests_py -q`: **`31 passed in 0.03s`**
* **Tests added (`test/unit/test_seq.py`):**
  1. `test_seq_stage3_jumps_all_conditions` — `JMPA` (`always`, `x--`, `y--` with `0/1/5/255` & `0->255` wrap, `txe` empty vs non-empty) and `JMPB` (`pin`, `npin`, `xnz`, `xz`) across `jmp_pin_sel` `0..11` and `12, 15` (always reads `0`), plus delay/side-set on jump.
  2. `test_seq_stage3_wait_and_stalls_with_sideset` — `WAIT 0/1` on `IO`/`PIN` and `12..15` with changing pins, verifying side-set applies on every stall tick, post-wait `delay` executes once satisfied, and `soft_reset` exits a `WAIT` stall cleanly.
  3. `test_seq_stage3_mov_and_fifo_stalls` — `MOV x/y` immediate (`0..63`), `MOV pull`/`push` stalling while TX empty / RX full with side-set active, same-clock host RX pop on full RX FIFO (verifying `push` stalls on `rx_full==1` and succeeds on the next clock; popped 0th byte `0x7F` reflects 2-FF `sync2` `0->1` latency on `IO0`), and `soft_reset` mid-stall clearing FIFOs & sequencer.
  4. `test_seq_stage3_full_random_model_comparison` — `20 × 3000` (`60,000`) clocks across all 8 opcodes `0..7`, random 64-word programs, `clk_div` `0..4`, `side_cfg`, `od_mask`, `jmp_pin_sel` `0..15`, `run_en`, `pin_raw`, simultaneous host TX push / RX pop, and occasional `soft_reset`, checking all RTL state, FIFOs, and flags against `Emulator` every single clock.
* **Inconsistencies noted:** None in RTL vs. model. Note on cocotb/Icarus teardown: clearing single-cycle host pulses (`seq_host_tx_wr_en`, `seq_host_rx_rd_en`, `seq_soft_reset`) at `FallingEdge` must be flushed with `await ReadWrite()` in `step_system`, otherwise returning at the end of a test leaves a pending `cbReadWriteSynch` callback that fires after `Py_Finalize()` in Icarus `vvp`.

## Stage 4 — Example Programs (`uart_tx.asm`, `spi_master.asm`, `i2c_write.asm`) & Verification Log

* **Files updated:** `test/unit/test_seq.py`, `docs/verification_log.md`
* **Gate results:**
  * `verilator --lint-only -Wall -y src src/seq.v`: **0 warnings**
  * `make -B` in `test/unit/`: **`TESTS=45 PASS=45 FAIL=0 SKIP=0`** (42 previous + 3 Stage 4 tests; `1,018,993.20 ns` simulated)
  * `tabbypy3 -m pytest tests_py -q`: **`31 passed in 0.03s`**
* **Tests added (`test/unit/test_seq.py`):**
  1. `test_seq_stage4_uart_tx` — Assembles `programs/uart_tx.asm` across `(clk_div, D)` in `((0,3), (3,3), (1,7), (5,1))`, verifies cycle-for-cycle match against `Emulator` (including composed trace equivalence) and bit-exact `decode_uart` framing for `[0xA5, 0x00, 0xFF, 0x3C]`.
  2. `test_seq_stage4_spi_master` — Assembles `programs/spi_master.asm` across `(clk_div, H)` in `((0,1), (2,1), (0,3), (3,0))`, verifies cycle-for-cycle match against `Emulator`, `SpiSlave` loopback `[0x5A, 0xC3, 0x00, 0xFF]`, fixed reply `0xA7` on `[0x3C, 0x81]`, and `SCK` idle-low / `H+2=3`-clock high duty cycle.
  3. `test_seq_stage4_i2c_write` — Assembles `programs/i2c_write.asm` (`od_mask=0b11`) across `(clk_div, Q)` in `((0,1), (2,1), (1,3))` for both `ACK` and `NACK` (`[0xA6, 0x3C]`), verifying cycle-for-cycle match of raw `(pc, io_val, io_oe, pout)` (with raw `io_oe==0`) and open-drain composed `(io_out, io_oe)`, exact `I2cSlave` `START`/`STOP` counts (`2`), captured bytes, and RX ACK/NACK bits (`[0,0]` / `[1,1]`).
* **Inconsistencies noted:** None. All three example programs match `Emulator` cycle-for-cycle on every clock.
