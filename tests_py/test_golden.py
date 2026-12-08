"""Golden-model + assembler tests.  Run with `pytest tests_py` or `python tests_py/test_golden.py`."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from model.emulator import Emulator            # noqa: E402
from tools.asm import assemble, AsmError       # noqa: E402


def read(name):
    return open(os.path.join(ROOT, "programs", name)).read()


def make(src, clk_div=0, od_mask=0, defines=None):
    prog = assemble(src, defines)
    e = Emulator()
    e.run_en = False
    for i, w in enumerate(prog.words):
        assert e.load_imem(i, w)
    e.write_config(clk_div, 0, od_mask, prog.side_cfg)
    e.run_en = True
    return e


def bit(trace, pin, i):
    return (trace[i][0] >> pin) & 1


# ------------------------------------------------------------------ assembler
def test_encodings():
    assert assemble("out IO0, 8, lsb 3").words == [0x2307]
    assert assemble("set IO3, 1").words == [0x0043]
    assert assemble("set oe IO2, 1").words == [0x00C2]
    assert assemble("pull").words == [0xA080]
    assert assemble("push").words == [0xA0C0]
    assert assemble("mov x, 63").words == [0xA03F]
    assert assemble("l: jmp x--, l").words == [0x8040]
    assert assemble("l: jmp xz, l").words == [0xC0C0]
    assert assemble("nop").words == [0x000F]
    assert assemble("out x, 1, msb").words == [0x2000 | (13 << 4) | 8]


def test_side_set_encoding():
    # N=2: field = en | value(2) | delay(2): side 3, delay 1 -> 1_11_01
    p = assemble(".side_set 2 0\nnop side 3 1")
    assert p.words == [(0b11101 << 8) | 0x0F] and p.side_cfg == 2
    p = assemble(".side_set 1 4\nnop side 0 7")
    assert p.words == [(0b10111 << 8) | 0x0F] and p.side_cfg == 0x41


def test_assembler_errors():
    for bad in ["set PIN0, 1", "in POUT0, 1, lsb", "mov x, 64", "out IO0, 9, lsb",
                "set oe POUT0, 1", "jmp always, nowhere", "foo", "nop side 1",
                "set IO0, 1 32", ".side_set 1 0\nnop 8", ".side_set 3 11"]:
        try:
            assemble(bad)
        except AsmError:
            continue
        raise AssertionError(f"expected AsmError for: {bad}")
    try:
        assemble("nop\n" * 65)
    except AsmError:
        pass
    else:
        raise AssertionError("expected IMEM overflow error")


# -------------------------------------------------------------- core behaviour
def test_delay_timing():
    e = make("set oe IO0, 1\nset oe IO1, 1\nset IO0, 0\nset IO0, 1 2\nset IO1, 0", clk_div=1)
    for _ in range(60):
        e.step()
    t = e.trace
    fall = next(i for i in range(len(t)) if bit(t, 0, i) == 0)
    rise = next(i for i in range(fall, len(t)) if bit(t, 0, i) == 1)
    assert rise - fall == 2              # next instruction: 1 tick = 2 clocks
    # `set IO0,1 [2]` holds for 1+2 ticks before `set IO1,0`: 3 ticks = 6 clocks
    low = next(i for i in range(rise, len(t)) if bit(t, 1, i) == 0)
    assert low - rise == 6


def test_stall_and_pull():
    e = make("pull\nset oe IO0, 1\nout IO0, 1, lsb\nj: jmp always, j", clk_div=0)
    for _ in range(20):
        e.step()
    assert e.pc == 0 and e.status()["tx_empty"]       # stalled on pull
    e.tx_push(0x01)
    for _ in range(20):
        e.step()
    assert e.pc == 3 and bit(e.trace, 0, -1) == 1 and e.io_oe & 1


def test_wait_and_input_latency():
    e = make("wait 1, PIN0\nset oe IO0, 1\nset IO0, 0", clk_div=0)
    for _ in range(10):
        e.step(pin_in=0)
    assert e.pc == 0
    for i in range(6):
        e.step(pin_in=1)
        if e.pc != 0:
            break
    # PIN0 high at clock 0 of this loop -> visible after 2-FF sync -> executes clock 2
    assert i == 2


def test_open_drain():
    e = make("set IO4, 0\nset IO4, 1", clk_div=0, od_mask=1 << 4)
    e.step()
    assert (e.io_out >> 4) & 1 == 0 and (e.io_oe >> 4) & 1 == 1      # low -> pulled down
    e.step()
    assert (e.io_oe >> 4) & 1 == 0                                  # high -> released


def test_out_to_x_and_branch():
    src = """
        mov x, 5
        pull
        out x, 1, msb        ; X <- OSR bit7 (clears X first)
        jmp xnz, one
        set oe IO0, 1
        set IO0, 0
        jmp always, end
one:    set oe IO0, 1
        set IO0, 1
end:    jmp always, end
    """
    for byte, expect in ((0x80, 1), (0x00, 0)):
        e = make(src)
        e.tx_push(byte)
        for _ in range(30):
            e.step()
        assert (e.io_out & 1) == expect and e.io_oe & 1


def test_loop_counts_and_mov_push():
    src = """
        mov x, 5
        mov y, 0
l:      jmp x--, l           ; spins 5 times then falls through
        in IO0, 8, lsb       ; pin driven high (io_in=0xFF gives all ones)
        push
end:    jmp always, end
    """
    e = make(src)
    for _ in range(60):
        e.step(io_in=0xFF)
    assert e.rx_pop() == 0xFF and e.rx_pop() is None


def test_soft_reset_keeps_imem_and_config():
    e = make("set oe IO0, 1\nj: jmp always, j", clk_div=3)
    for _ in range(50):
        e.step()
    assert e.pc == 1 and e.io_oe & 1
    e.write_config(3, 0x80, 0)
    assert e.pc == 0 and e.io_oe == 0 and e.imem[0] != 0 and e.clk_div == 3


def test_imem_write_blocked_while_running():
    e = Emulator()
    assert e.load_imem(0, 0x1234) is False


def test_hard_reset_clears_config():
    e = Emulator()
    e.run_en = False
    e.write_config(clk_div=7, ctrl=0x05, od_mask=0x3C, side_cfg=0x41)
    e.hard_reset()
    assert (e.clk_div, e.ctrl, e.od_mask, e.side_cfg) == (0, 0, 0, 0)
    assert e.run_en is False


def test_ctrl_reserved_bits_ignored():
    e = make("mov x, 3\nj: jmp always, j")
    for _ in range(5):
        e.step()
    assert e.x == 3
    e.write_config(0, 0x75, 0)
    assert e.ctrl == 0x05 and e.x == 3


def test_out_x_one_bit_lsb_lands_in_bit7():
    # bits shift in like the ISR; with count 1, LSB-first lands in bit 7
    src = """
        mov x, 5
        pull
        out x, 1, lsb
end:    jmp always, end
    """
    e = make(src)
    e.tx_push(0x01)
    for _ in range(10):
        e.step()
    assert e.x == 0x80


# ------------------------------------------------------------------ UART TX
def decode_uart(trace, pin, B):
    """Return list of bytes; assert every bit window is exactly B clocks and constant."""
    out, i, n = [], 0, len(trace)
    while i < n:
        if bit(trace, pin, i) == 0:
            assert i + 10 * B <= n, "truncated frame"
            frame = []
            for k in range(10):
                win = {bit(trace, pin, i + k * B + j) for j in range(B)}
                assert len(win) == 1, f"bit {k} not stable for {B} clocks"
                frame.append(win.pop())
            assert frame[0] == 0 and frame[9] == 1, "bad start/stop"
            out.append(sum(b << k for k, b in enumerate(frame[1:9])))
            i += 10 * B
        else:
            i += 1
    return out


def test_uart_tx_waveform():
    for clk_div, d in ((0, 3), (3, 3), (1, 7), (5, 1)):
        B = (d + 1) * (clk_div + 1)
        e = make(read("uart_tx.asm"), clk_div=clk_div, defines={"D": d})
        for b in (0xA5, 0x00, 0xFF, 0x3C):
            assert e.tx_push(b)
        for _ in range(60 * B):
            e.step()
        assert decode_uart(e.trace, 0, B) == [0xA5, 0x00, 0xFF, 0x3C], (clk_div, d)
        # start bits begin only after a byte is available; line idles high
        assert bit(e.trace, 0, -1) == 1


# ------------------------------------------------------------------ SPI master
class SpiSlave:
    """Mode-0 slave: drives MISO MSB first, shifts MOSI in on rising SCK."""
    def __init__(self, reply=None, loopback=False):
        self.reply, self.loopback = reply, loopback
        self.sck = 0; self.cs_n = 1; self.idx = 0; self.rx = 0; self.rising = 0; self.mosi = 0

    def update(self, sck, mosi, cs_n):
        if self.cs_n and not cs_n:
            self.idx, self.rx, self.rising = 0, 0, 0
        if not cs_n:
            if sck and not self.sck:
                self.rx = (self.rx << 1) | mosi
                self.rising += 1
            if not sck and self.sck:
                self.idx += 1
        self.sck, self.cs_n, self.mosi = sck, cs_n, mosi

    @property
    def miso(self):
        if self.loopback:
            return self.mosi
        return (self.reply >> (7 - self.idx)) & 1 if self.idx < 8 else 0


def run_spi(e, slave, bytes_out, max_clocks=20000):
    for b in bytes_out:
        assert e.tx_push(b)
    got, results = [], []
    for _ in range(max_clocks):
        out = e.io_out
        slave.update(out & 1, (out >> 1) & 1, (out >> 3) & 1)
        e.step(io_in=slave.miso << 2)
        if slave.cs_n == 1 and slave.rising == 8:
            got.append(slave.rx); slave.rising = 0
        while True:
            r = e.rx_pop()
            if r is None:
                break
            results.append(r)
        if len(results) == len(bytes_out):
            break
    return got, results


def test_spi_loopback_and_slave():
    for clk_div, h in ((0, 1), (2, 1), (0, 3), (3, 0)):
        e = make(read("spi_master.asm"), clk_div=clk_div, defines={"H": h})
        # loopback: MISO = MOSI, expect to receive what we send
        sl = SpiSlave(loopback=True)
        got, res = run_spi(e, sl, [0x5A, 0xC3, 0x00, 0xFF])
        assert got == res == [0x5A, 0xC3, 0x00, 0xFF], (clk_div, h, got, res)
        # real slave with a fixed reply byte
        e = make(read("spi_master.asm"), clk_div=clk_div, defines={"H": h})
        sl = SpiSlave(reply=0xA7)
        got, res = run_spi(e, sl, [0x3C, 0x81])
        assert got == [0x3C, 0x81] and res == [0xA7, 0xA7], (clk_div, h, got, res)


def test_spi_clock_idle_and_duty():
    e = make(read("spi_master.asm"), clk_div=0, defines={"H": 1})
    sl = SpiSlave(loopback=True)
    run_spi(e, sl, [0x55])
    t = e.trace
    assert bit(t, 0, 3) == 0 and bit(t, 0, -1) == 0                # SCK idles low
    highs, lows, cur, start = [], [], bit(t, 0, 0), 0
    for i in range(1, len(t)):
        if bit(t, 0, i) != cur:
            (highs if cur else lows).append(i - start)
            cur, start = bit(t, 0, i), i
    assert highs[:8] == [3 + 0] * 8 or set(highs[:8]) == {3}       # H+2 = 3 clocks high


# ------------------------------------------------------------------ I2C master
class I2cSlave:
    """Minimal slave: detects START/STOP, samples 8 bits on SCL rising, ACKs (or NACKs)."""
    def __init__(self, ack=True):
        self.ack, self.pull = ack, 0       # pull=1 -> slave holds SDA low
        self.sda = self.scl = 1
        self.state, self.n, self.sh = "idle", 0, 0
        self.bytes, self.starts, self.stops = [], 0, 0

    def update(self, sda, scl):
        if self.scl and scl and self.sda and not sda:           # START
            self.state, self.n, self.sh = "data", 0, 0
            self.starts += 1
        elif self.scl and scl and not self.sda and sda:         # STOP
            self.state, self.pull = "idle", 0
            self.stops += 1
        elif scl and not self.scl and self.state == "data":     # SCL rising: sample
            self.sh = (self.sh << 1) | sda
            self.n += 1
        elif scl and not self.scl and self.state == "ack":
            pass
        elif not scl and self.scl:                               # SCL falling
            if self.state == "data" and self.n == 8:
                self.bytes.append(self.sh)
                self.state, self.pull = "ack", int(self.ack)
            elif self.state == "ack":
                self.state, self.pull = "idle", 0
        self.sda, self.scl = sda, scl


def test_i2c_write():
    for clk_div, q in ((0, 1), (2, 1), (1, 3)):
        for ack in (True, False):
            e = make(read("i2c_write.asm"), clk_div=clk_div, od_mask=0b11, defines={"Q": q})
            sl = I2cSlave(ack=ack)
            data = [0xA6, 0x3C]
            for b in data:
                e.tx_push(b)
            res = []
            for _ in range(8000):
                oe, out = e.io_oe, e.io_out
                sda_m = (out & 1) if oe & 1 else 1                 # open-drain wired-AND with pull-up
                scl_m = ((out >> 1) & 1) if oe & 2 else 1
                sda = sda_m & (0 if sl.pull else 1)
                sl.update(sda, scl_m)
                e.step(io_in=sda | (scl_m << 1))
                r = e.rx_pop()
                if r is not None:
                    res.append(r)
                if len(res) == len(data):
                    break
            assert sl.bytes == data and sl.starts == 2 and sl.stops == 2, (clk_div, q, sl.bytes)
            assert res == [0 if ack else 1] * 2, (clk_div, q, ack, res)


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print("PASS", name)
            except Exception as ex:
                fails += 1; print("FAIL", name, "->", repr(ex))
    sys.exit(1 if fails else 0)
