"""Tests for the byte-level HostSPI wire model (model/host_spi.py)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THIS_DIR = os.path.dirname(os.path.abspath(__file__))
for p in (ROOT, THIS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from model.emulator import Emulator              # noqa: E402
from model.host_spi import HostSPI, NOP_WORD     # noqa: E402
from test_golden import bit, decode_uart, read   # noqa: E402
from tools.asm import assemble                   # noqa: E402


def _make_stopped():
    e = Emulator()
    e.run_en = False
    return e, HostSPI(e)


def test_happy_paths():
    e, spi = _make_stopped()

    # Write IMEM
    assert spi.transfer([0x01, 0x07, 0xAB, 0xCD]) == [0, 0, 0, 0]
    assert e.imem[7] == 0xABCD

    # Push TX
    assert spi.transfer([0x02, 0x5A]) == [0, 0]
    assert list(e.tx) == [0x5A]

    # Pop RX (push via program instruction; nop 1 lets 2-FF sync capture io_in=0xFF)
    rx_prog = assemble("nop 1\nin IO0, 8, lsb\npush\nj: jmp always, j")
    for i, w in enumerate(rx_prog.words):
        spi.write_imem(i, w)
    e.run_en = True
    for _ in range(15):
        e.step(io_in=0xFF)
    assert spi.pop_rx() == 0xFF
    assert len(e.rx) == 0

    # Config
    e.run_en = False
    assert spi.transfer([0x04, 0x12, 0x34, 0x09, 0xAA, 0x42]) == [0] * 6
    assert (e.clk_div, e.ctrl, e.od_mask, e.side_cfg) == (0x1234, 0x09, 0xAA, 0x42)

    # Status
    st = spi.status()
    assert st == {
        "busy": 0,
        "rx_full": 0,
        "rx_valid": 0,
        "tx_full": 0,
        "tx_empty": 0,
        "pc": 3,
    }


def test_imem_write_gated_by_run_en():
    e = Emulator()  # run_en defaults to True
    spi = HostSPI(e)
    e.imem[3] = 0x1111
    spi.write_imem(3, 0x2222)
    assert e.imem[3] == 0x1111

    e.run_en = False
    spi.write_imem(3, 0x2222)
    assert e.imem[3] == 0x2222


def test_imem_address_masking():
    e, spi = _make_stopped()
    spi.write_imem(0x45, 0xBEEF)
    assert e.imem[5] == 0xBEEF
    spi.write_imem(0x3F, 0xCAFE)
    assert e.imem[63] == 0xCAFE


def test_tx_push_full_dropped():
    e, spi = _make_stopped()
    for i in range(8):
        spi.push_tx(0x10 + i)
    assert len(e.tx) == 8
    spi.push_tx(0x99)
    assert list(e.tx) == [0x10 + i for i in range(8)]


def test_pop_rx_empty_vs_stored_zero():
    e, spi = _make_stopped()
    # Empty RX returns 0x00 and RX_VALID is 0
    assert spi.status()["rx_valid"] == 0
    assert spi.pop_rx() == 0x00
    assert len(e.rx) == 0

    # Push real 0x00 and 0xFF into RX via program (nop 1 warms 2-FF synchronizers)
    prog = assemble("nop 1\nin IO0, 8, lsb\npush\nj: jmp always, j")
    spi.load_program(prog.words)
    e.run_en = True
    for _ in range(15):
        e.step(io_in=0x00)
    assert spi.status()["rx_valid"] == 1
    assert spi.pop_rx() == 0x00
    assert spi.status()["rx_valid"] == 0

    # Non-empty non-zero byte pops one entry
    e.write_config(0, 0x80, 0, 0)  # soft_reset keeps IMEM
    for _ in range(15):
        e.step(io_in=0xFF)
    e.rx.append(0x33)
    assert spi.pop_rx() == 0xFF
    assert list(e.rx) == [0x33]


def test_status_flag_bits_and_pc():
    e, spi = _make_stopped()
    # Initially run_en=False, tx empty, rx empty, pc=0 -> TX_EMPTY (bit4) = 1
    resp = spi.transfer([0x05, 0x00, 0x00])
    assert resp == [0x00, 0b00010000, 0x00]

    # BUSY (bit0)
    e.run_en = True
    assert spi.transfer([0x05, 0x00, 0x00])[1] == 0b00010001

    # TX_FULL (bit3, clears TX_EMPTY bit4)
    for i in range(8):
        spi.push_tx(i)
    assert spi.transfer([0x05, 0x00, 0x00])[1] == 0b00001001

    # RX_VALID (bit2)
    e.rx.append(0x42)
    assert spi.transfer([0x05, 0x00, 0x00])[1] == 0b00001101

    # RX_FULL (bit1) + RX_VALID (bit2)
    for i in range(7):
        e.rx.append(i)
    assert spi.transfer([0x05, 0x00, 0x00])[1] == 0b00001111

    # PC byte = pc & 0x3F with upper bits 0
    e.pc = 0x2A
    resp = spi.transfer([0x05, 0x00, 0x00])
    assert resp[2] == 0x2A and (resp[2] & 0xC0) == 0

    # Truncated status transfers return available MISO bytes and change nothing
    assert spi.transfer([0x05]) == [0x00]
    assert spi.transfer([0x05, 0x00]) == [0x00, 0b00001111]
    assert len(e.rx) == 8 and len(e.tx) == 8 and e.pc == 0x2A


def test_unknown_commands_ignored():
    e, spi = _make_stopped()
    snap = (list(e.imem), list(e.tx), list(e.rx), e.clk_div, e.ctrl, e.od_mask, e.side_cfg, e.pc)
    for cmd in (0x00, 0x06, 0xFF):
        assert spi.transfer([cmd, 0x12, 0x34, 0x56]) == [0, 0, 0, 0]
        assert (list(e.imem), list(e.tx), list(e.rx), e.clk_div, e.ctrl,
                e.od_mask, e.side_cfg, e.pc) == snap


def test_truncated_transfers_change_nothing():
    e, spi = _make_stopped()
    e.imem[2] = 0x1234
    e.rx.append(0x77)
    e.write_config(0x1111, 0x03, 0x22, 0x41)

    # 0x01 truncated: 1, 2, 3 bytes
    assert spi.transfer([0x01]) == [0]
    assert spi.transfer([0x01, 0x02]) == [0, 0]
    assert spi.transfer([0x01, 0x02, 0xAA]) == [0, 0, 0]
    assert e.imem[2] == 0x1234

    # 0x02 truncated: 1 byte
    assert spi.transfer([0x02]) == [0]
    assert len(e.tx) == 0

    # 0x03 truncated: 1 byte removes nothing
    assert spi.transfer([0x03]) == [0]
    assert list(e.rx) == [0x77]

    # 0x04 truncated: 1..5 bytes
    for length in range(1, 6):
        payload = [0x04, 0x99, 0x88, 0x85, 0x77, 0x66][:length]
        assert spi.transfer(payload) == [0] * length
        assert (e.clk_div, e.ctrl, e.od_mask, e.side_cfg) == (0x1111, 0x03, 0x22, 0x41)
        assert list(e.rx) == [0x77]


def test_extra_bytes_ignored():
    e, spi = _make_stopped()
    assert spi.transfer([0x02, 0xA1, 0xB2, 0xC3, 0xD4]) == [0, 0, 0, 0, 0]
    assert list(e.tx) == [0xA1]

    e.rx.extend([0x11, 0x22])
    assert spi.transfer([0x03, 0xFF, 0xEE, 0xDD]) == [0x00, 0x11, 0x00, 0x00]
    assert list(e.rx) == [0x22]


def test_config_soft_reset_and_reserved_ctrl():
    e, spi = _make_stopped()
    e.imem[0] = 0xABCD
    e.x = 7
    e.pc = 5

    # ctrl = 0x75: bits [6:4] ignored, no soft reset
    spi.config(0x0004, 0x75, 0x0F, 0x21)
    assert e.ctrl == 0x05
    assert e.x == 7 and e.pc == 5

    # ctrl = 0x85: triggers soft reset while keeping IMEM and new config
    spi.config(0x0009, 0x85, 0x03, 0x42)
    assert e.x == 0 and e.pc == 0
    assert e.imem[0] == 0xABCD
    assert (e.clk_div, e.ctrl, e.od_mask, e.side_cfg) == (0x0009, 0x05, 0x03, 0x42)


def test_miso_zero_on_non_data_bytes():
    e, spi = _make_stopped()
    e.rx.append(0x55)
    assert spi.transfer([0x01, 0x00, 0x11, 0x22]) == [0, 0, 0, 0]
    assert spi.transfer([0x02, 0x33]) == [0, 0]
    assert spi.transfer([0x04, 0, 1, 2, 3, 4]) == [0] * 6
    assert spi.transfer([0x03, 0x99])[0] == 0
    assert spi.transfer([0x05, 0x99, 0x88])[0] == 0


def test_load_program_fills_nop_and_validates():
    e, spi = _make_stopped()
    spi.load_program([0x1111, 0x2222, 0x3333])
    assert e.imem[:3] == [0x1111, 0x2222, 0x3333]
    assert e.imem[3:] == [NOP_WORD] * 61

    # Refuses > 64 words
    try:
        spi.load_program([NOP_WORD] * 65)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for > 64 words")

    # Refuses while run_en is True
    e.run_en = True
    try:
        spi.load_program([0x4444])
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected RuntimeError when run_en is True")


def test_uart_tx_end_to_end_via_host_spi():
    for clk_div, d in ((0, 3), (3, 3), (1, 7), (5, 1)):
        B = (d + 1) * (clk_div + 1)
        prog = assemble(read("uart_tx.asm"), defines={"D": d})
        e = Emulator()
        e.run_en = False
        spi = HostSPI(e)
        spi.load_program(prog.words)
        spi.config(clk_div=clk_div, ctrl=0, od_mask=0, side_cfg=prog.side_cfg)
        for b in (0xA5, 0x00, 0xFF, 0x3C):
            spi.push_tx(b)
        e.run_en = True
        for _ in range(60 * B):
            e.step()
        assert decode_uart(e.trace, 0, B) == [0xA5, 0x00, 0xFF, 0x3C], (clk_div, d)
        assert bit(e.trace, 0, -1) == 1
