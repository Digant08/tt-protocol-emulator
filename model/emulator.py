"""Cycle-accurate golden model of the protocol emulator sequencer (ISA v1.1).

One call to Emulator.step() == one clock edge of the chip.  Covers the sequencer,
FIFOs, shift registers, pin logic, side-set and 2-FF input synchronizers.  The SPI
host interface is modelled at command level (load_imem, write_config, tx_push,
rx_pop, status); bit-level host SPI belongs to the RTL testbench.

Conventions (full text in docs/isa_v1_1.md):
  * A tick happens every CLK_DIV+1 clocks (CLK_DIV=0 -> every clock).
  * An instruction executes on one tick, then waits `delay` more ticks.
  * Outputs are registered: an instruction executing on a clock edge is visible on
    io_out/io_oe/pout when step() returns (i.e. right after that edge).
  * Inputs are read from the 2nd synchronizer flop (2 clocks of latency).
"""
from collections import deque

OP_SET, OP_OUT, OP_IN, OP_WAIT, OP_JMPA, OP_MOV, OP_JMPB, OP_RSVD = range(8)
IMEM_DEPTH = 64
FIFO_DEPTH = 8

# JMPA conds ([7:6]) and JMPB conds ([7:6])
JA_ALWAYS, JA_XDEC, JA_YDEC, JA_TXE = range(4)
JB_PIN1, JB_PIN0, JB_XNZ, JB_XZ = range(4)
MOV_X, MOV_Y, MOV_PULL, MOV_PUSH = range(4)
DEST_NULL, DEST_X, DEST_Y = 12, 13, 14        # OUT destinations (pin ids 12..14)


class Emulator:
    def __init__(self, trace=True):
        self.imem = [0] * IMEM_DEPTH      # NOT cleared by reset (as in RTL)
        self.clk_div = 0
        self.ctrl = 0                     # [3:0] jmp_pin_sel, [7] soft_reset (self-clearing)
        self.od_mask = 0                  # open-drain mask for IO0..IO7
        self.side_cfg = 0                 # [1:0] side-set width N, [7:4] base pin id
        self.run_en = True
        self.trace = [] if trace else None
        self.hard_reset()

    # ------------------------------------------------------------------ reset
    def _reset_core(self):
        self.pc = 0
        self.x = 0
        self.y = 0
        self.osr = 0
        self.isr = 0
        self.tx = deque()
        self.rx = deque()
        self.pin_val = 0xFF               # IO0..7 idle high
        self.oe = 0x00
        self.pout = 0x0
        self.presc = 0
        self.delay_left = 0
        self.bit_idx = 0

    def hard_reset(self):
        """rst_n asserted: everything except IMEM contents."""
        self._reset_core()
        self.clk_div = 0
        self.ctrl = 0
        self.od_mask = 0
        self.side_cfg = 0
        self.sync1 = 0
        self.sync2 = 0
        self.cycle = 0

    def soft_reset(self):
        """ctrl[7] write: sequencer/FIFO state only; config, IMEM, synchronizers kept."""
        self._reset_core()

    # ------------------------------------------------------- host-side commands
    def load_imem(self, addr, word):
        """SPI cmd 0x01. Accepted only while RUN_EN == 0. Returns True if written."""
        if self.run_en:
            return False
        if not 0 <= addr < IMEM_DEPTH:
            raise ValueError("IMEM address out of range")
        self.imem[addr] = word & 0xFFFF
        return True

    def tx_push(self, byte):
        """SPI cmd 0x02. Returns False (byte dropped) if TX FIFO is full."""
        if len(self.tx) >= FIFO_DEPTH:
            return False
        self.tx.append(byte & 0xFF)
        return True

    def rx_pop(self):
        """SPI cmd 0x03. Returns None if RX FIFO is empty."""
        return self.rx.popleft() if self.rx else None

    def write_config(self, clk_div, ctrl, od_mask, side_cfg=0):
        """SPI cmd 0x04: CLK_DIV[15:0], ctrl[7:0], od_mask[7:0], side_cfg[7:0]."""
        self.clk_div = clk_div & 0xFFFF
        self.ctrl = ctrl & 0x0F
        self.od_mask = od_mask & 0xFF
        self.side_cfg = side_cfg & 0xFF
        if ctrl & 0x80:
            self.soft_reset()

    def status(self):
        """SPI cmd 0x05."""
        return {
            "busy": int(self.run_en),
            "rx_full": int(len(self.rx) == FIFO_DEPTH),
            "rx_valid": int(len(self.rx) > 0),
            "tx_full": int(len(self.tx) == FIFO_DEPTH),
            "tx_empty": int(len(self.tx) == 0),
            "pc": self.pc,
        }

    # ------------------------------------------------------------ pin outputs
    @property
    def io_out(self):
        return self.pin_val & ~self.od_mask & 0xFF

    @property
    def io_oe(self):
        od = self.od_mask
        return ((self.oe & ~od) | (~self.pin_val & od)) & 0xFF

    @property
    def uo_out(self):
        """uo_out[3:0] = MISO(0 here), TX_FULL, RX_VALID, BUSY; [7:4] = POUT0..3."""
        st = self.status()
        return (self.pout << 4) | (st["busy"] << 3) | (st["rx_valid"] << 2) | (st["tx_full"] << 1)

    # --------------------------------------------------------------- internals
    def _read_pin(self, pid):
        return (self.sync2 >> pid) & 1 if pid < 12 else 0

    def _write_pin(self, pid, v):
        if pid < 8:
            self.pin_val = (self.pin_val & ~(1 << pid) & 0xFF) | (v << pid)
        elif pid < 12:
            b = pid - 8
            self.pout = (self.pout & ~(1 << b) & 0xF) | (v << b)
        # 12..15: no-op

    def _advance(self):
        self.pc = (self.pc + 1) % IMEM_DEPTH

    @staticmethod
    def _shift_in(reg, bit, msb):
        return ((reg << 1) | bit) & 0xFF if msb else (reg >> 1) | (bit << 7)

    def _tick(self):
        if self.delay_left > 0:
            self.delay_left -= 1
            return
        w = self.imem[self.pc]
        op, field, opr = w >> 13, (w >> 8) & 31, w & 0xFF

        # split the 5-bit field: [side_en][side value (N bits)][delay]
        n_side = self.side_cfg & 3
        if n_side:
            side_en = (field >> 4) & 1
            side_val = (field >> (4 - n_side)) & ((1 << n_side) - 1)
            dly = field & ((1 << (4 - n_side)) - 1)
        else:
            side_en, side_val, dly = 0, 0, field

        stall = False

        if op == OP_SET:
            tgt, val, pid = (opr >> 7) & 1, (opr >> 6) & 1, opr & 15
            if tgt == 0:
                self._write_pin(pid, val)
            elif pid < 8 and not (self.od_mask >> pid) & 1:
                self.oe = (self.oe & ~(1 << pid) & 0xFF) | (val << pid)
            self._advance()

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

        elif op == OP_WAIT:
            level, pid = (opr >> 7) & 1, opr & 15
            if self._read_pin(pid) != level:
                stall = True
            else:
                self._advance()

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

        else:                               # 111 reserved: NOP
            self._advance()

        # side-set: applied on every evaluation (stall ticks and every OUT/IN bit),
        # after the main effect, so it wins on a pin conflict.
        if side_en:
            base = (self.side_cfg >> 4) & 15
            for i in range(n_side):
                self._write_pin(base + i, (side_val >> i) & 1)

        if not stall:
            self.delay_left = dly

    # -------------------------------------------------------------------- step
    def step(self, io_in=0, pin_in=0):
        """Advance one clock. io_in = IO0..7 pad levels, pin_in = PIN0..3 levels."""
        raw = (io_in & 0xFF) | ((pin_in & 0xF) << 8)
        if self.run_en:
            if self.presc >= self.clk_div:
                self.presc = 0
                self._tick()
            else:
                self.presc += 1
        self.sync2, self.sync1 = self.sync1, raw
        self.cycle += 1
        if self.trace is not None:
            self.trace.append((self.io_out, self.io_oe, self.pout))
