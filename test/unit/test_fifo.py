# SPDX-FileCopyrightText: © 2026 Digant Panara
# SPDX-License-Identifier: Apache-2.0

from collections import deque
import os
import random
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from model.emulator import Emulator  # noqa: E402


async def reset_fifo(dut, cycles=3):
    """Hold synchronous reset low, initialize all inputs cleanly, release on falling edge."""
    dut.rst_n.value = 0
    dut.clr.value = 0
    dut.en.value = 0
    dut.clk_div.value = 0
    dut.sync_d.value = 0
    dut.fifo_clr.value = 0
    dut.fifo_wr_en.value = 0
    dut.fifo_wr_data.value = 0
    dut.fifo_rd_en.value = 0
    dut.imem_we.value = 0
    dut.imem_waddr.value = 0
    dut.imem_wdata.value = 0
    dut.imem_raddr.value = 0
    dut.dec_instr.value = 0
    dut.dec_side_cfg.value = 0
    for _ in range(cycles):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1


async def step_fifo(dut, wr_en=0, wr_data=0, rd_en=0, clr=0):
    """Drive FIFO inputs on falling edge, settle combinational outputs, clock once."""
    dut.fifo_wr_en.value = wr_en
    dut.fifo_wr_data.value = wr_data
    dut.fifo_rd_en.value = rd_en
    dut.fifo_clr.value = clr
    await ReadOnly()
    pre_rd_data = int(dut.fifo_rd_data.value)
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    return pre_rd_data


def assert_flags(dut, empty, full, rd_data=None):
    assert int(dut.fifo_empty.value) == empty
    assert int(dut.fifo_full.value) == full
    if rd_data is not None:
        assert int(dut.fifo_rd_data.value) == rd_data


@cocotb.test()
async def test_fifo_reset_state(dut):
    """After reset: empty=1, full=0, rd_data==0."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await reset_fifo(dut)
    assert_flags(dut, empty=1, full=0, rd_data=0x00)


@cocotb.test()
async def test_fifo_fill_drop_and_drain(dut):
    """Push 8 distinct bytes (full=1), 9th push dropped, drain in order, then empty=1 & rd_data=0."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await reset_fifo(dut)

    payload = [0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88]
    for idx, b in enumerate(payload):
        await step_fifo(dut, wr_en=1, wr_data=b)
        assert_flags(dut, empty=0, full=int(idx == 7), rd_data=payload[0])

    # 9th push must be dropped while full=1.
    await step_fifo(dut, wr_en=1, wr_data=0x99)
    assert_flags(dut, empty=0, full=1, rd_data=payload[0])

    # Drain all 8 bytes and check exact order.
    got = []
    for _ in range(8):
        got.append(await step_fifo(dut, rd_en=1))
    assert got == payload, f"got {got}, expected {payload}"
    assert_flags(dut, empty=1, full=0, rd_data=0x00)


@cocotb.test()
async def test_fifo_rd_en_on_empty_ignored(dut):
    """rd_en while empty is ignored and does not corrupt pointers."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await reset_fifo(dut)

    for _ in range(4):
        v = await step_fifo(dut, rd_en=1)
        assert v == 0x00
        assert_flags(dut, empty=1, full=0, rd_data=0x00)

    await step_fifo(dut, wr_en=1, wr_data=0x5A)
    assert_flags(dut, empty=0, full=0, rd_data=0x5A)
    assert await step_fifo(dut, rd_en=1) == 0x5A
    assert_flags(dut, empty=1, full=0, rd_data=0x00)


@cocotb.test()
async def test_fifo_front_visible_without_rd_en(dut):
    """Front byte appears on rd_data immediately after push and holds until rd_en asserts."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await reset_fifo(dut)

    await step_fifo(dut, wr_en=1, wr_data=0xA7)
    assert_flags(dut, empty=0, full=0, rd_data=0xA7)

    # Idle clocks and an extra push must not advance rp.
    await step_fifo(dut)
    assert_flags(dut, empty=0, full=0, rd_data=0xA7)
    await step_fifo(dut, wr_en=1, wr_data=0xB8)
    assert_flags(dut, empty=0, full=0, rd_data=0xA7)
    await step_fifo(dut)
    assert_flags(dut, empty=0, full=0, rd_data=0xA7)

    # Pop 0xA7 -> front immediately becomes 0xB8.
    assert await step_fifo(dut, rd_en=1) == 0xA7
    assert_flags(dut, empty=0, full=0, rd_data=0xB8)
    assert await step_fifo(dut, rd_en=1) == 0xB8
    assert_flags(dut, empty=1, full=0, rd_data=0x00)


@cocotb.test()
async def test_fifo_wrap_around(dut):
    """Wrap both 3-bit pointers repeatedly across >40 push/pop ops at varying occupancy."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await reset_fifo(dut)

    ref = deque()
    val = 1
    for _ in range(12):
        for _ in range(5):
            await step_fifo(dut, wr_en=1, wr_data=val & 0xFF)
            if len(ref) < 8:
                ref.append(val & 0xFF)
            val += 1
        for _ in range(4):
            got = await step_fifo(dut, rd_en=1)
            exp = ref.popleft()
            assert got == exp, f"got {got:#x}, expected {exp:#x}"
            assert_flags(dut, empty=int(len(ref) == 0), full=int(len(ref) == 8),
                         rd_data=ref[0] if ref else 0)

    while ref:
        assert await step_fifo(dut, rd_en=1) == ref.popleft()
    assert_flags(dut, empty=1, full=0, rd_data=0x00)


@cocotb.test()
async def test_fifo_simultaneous_wr_rd(dut):
    """Simultaneous wr_en+rd_en: mid occupancy preserves count; empty writes only; full reads only."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await reset_fifo(dut)

    # 1) At empty: write happens, read is ignored.
    got = await step_fifo(dut, wr_en=1, wr_data=0xAA, rd_en=1)
    assert got == 0x00
    assert_flags(dut, empty=0, full=0, rd_data=0xAA)

    # 2) At mid occupancy ([0xAA, 0xBB, 0xCC]): count unchanged, order preserved.
    await step_fifo(dut, wr_en=1, wr_data=0xBB)
    await step_fifo(dut, wr_en=1, wr_data=0xCC)
    assert await step_fifo(dut, wr_en=1, wr_data=0xDD, rd_en=1) == 0xAA
    assert_flags(dut, empty=0, full=0, rd_data=0xBB)
    assert [await step_fifo(dut, rd_en=1) for _ in range(3)] == [0xBB, 0xCC, 0xDD]
    assert_flags(dut, empty=1, full=0, rd_data=0x00)

    # 3) At full (8 bytes): read happens, write is dropped, count becomes 7.
    full_bytes = [0x10 + i for i in range(8)]
    for b in full_bytes:
        await step_fifo(dut, wr_en=1, wr_data=b)
    assert_flags(dut, empty=0, full=1, rd_data=0x10)

    assert await step_fifo(dut, wr_en=1, wr_data=0xEE, rd_en=1) == 0x10
    assert_flags(dut, empty=0, full=0, rd_data=0x11)
    rem = [await step_fifo(dut, rd_en=1) for _ in range(7)]
    assert rem == full_bytes[1:], f"got {rem}, expected {full_bytes[1:]}"
    assert_flags(dut, empty=1, full=0, rd_data=0x00)


@cocotb.test()
async def test_fifo_clr_empties_and_recovers(dut):
    """clr empties the FIFO (flags and rd_data==0) and normal operation resumes."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await reset_fifo(dut)

    for b in (0xCA, 0xFE, 0xBA, 0xBE):
        await step_fifo(dut, wr_en=1, wr_data=b)
    assert_flags(dut, empty=0, full=0, rd_data=0xCA)

    # Assert clr (even alongside wr_en/rd_en) -> resets pointers and count.
    await step_fifo(dut, wr_en=1, wr_data=0x99, rd_en=1, clr=1)
    assert_flags(dut, empty=1, full=0, rd_data=0x00)

    await step_fifo(dut, wr_en=1, wr_data=0x42)
    await step_fifo(dut, wr_en=1, wr_data=0x43)
    assert_flags(dut, empty=0, full=0, rd_data=0x42)
    assert await step_fifo(dut, rd_en=1) == 0x42
    assert await step_fifo(dut, rd_en=1) == 0x43
    assert_flags(dut, empty=1, full=0, rd_data=0x00)


@cocotb.test()
async def test_fifo_randomized_reference(dut):
    """3000 clocks of random wr_en/rd_en/wr_data/clr vs a Python deque reference model."""
    seed = 0x51F02026
    dut._log.info(f"Randomized FIFO test seed = {seed:#x}")
    print(f"Randomized FIFO test seed = {seed:#x}")
    rng = random.Random(seed)

    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await reset_fifo(dut)

    ref = deque()
    for clk_idx in range(3000):
        clr = 1 if rng.random() < 0.01 else 0
        wr_en = rng.randint(0, 1)
        rd_en = rng.randint(0, 1)
        wr_data = rng.randrange(0, 256)

        dut.fifo_clr.value = clr
        dut.fifo_wr_en.value = wr_en
        dut.fifo_wr_data.value = wr_data
        dut.fifo_rd_en.value = rd_en

        await ReadOnly()
        # Check combinational outputs before the clock edge.
        exp_empty = int(len(ref) == 0)
        exp_full = int(len(ref) == 8)
        exp_rd_data = ref[0] if ref else 0x00
        assert int(dut.fifo_empty.value) == exp_empty, f"clk {clk_idx} pre empty mismatch"
        assert int(dut.fifo_full.value) == exp_full, f"clk {clk_idx} pre full mismatch"
        assert int(dut.fifo_rd_data.value) == exp_rd_data, f"clk {clk_idx} pre rd_data mismatch"

        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)

        # Advance Python reference with the same accept rules.
        if clr:
            ref.clear()
        else:
            wr_ok = wr_en and len(ref) < 8
            rd_ok = rd_en and len(ref) > 0
            if wr_ok:
                ref.append(wr_data)
            if rd_ok:
                ref.popleft()

        assert int(dut.fifo_empty.value) == int(len(ref) == 0), f"clk {clk_idx} empty mismatch"
        assert int(dut.fifo_full.value) == int(len(ref) == 8), f"clk {clk_idx} full mismatch"
        assert int(dut.fifo_rd_data.value) == (ref[0] if ref else 0x00), (
            f"clk {clk_idx} rd_data mismatch"
        )


@cocotb.test()
async def test_model_vs_rtl_fifo_sequence(dut):
    """Compare Emulator TX FIFO (tx_push + pull execution) vs RTL fifo8x8 for a push/pop sequence."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await reset_fifo(dut)

    e = Emulator(trace=False)
    e.run_en = False
    for addr in range(64):
        assert e.load_imem(addr, 0xA080)  # pull (MOV_PULL): pops TX FIFO -> OSR
    e.write_config(clk_div=0, ctrl=0, od_mask=0, side_cfg=0)
    e.run_en = True

    # Sequential operations: ("push", byte), ("pop", None), ("clr", None)
    ops = [
        ("push", 0x01), ("push", 0x02), ("push", 0x03),
        ("pop", None),
        ("push", 0x10), ("push", 0x20), ("push", 0x30), ("push", 0x40),
        ("push", 0x50), ("push", 0x60), ("push", 0x70),  # 9th push when full -> dropped
        ("pop", None), ("pop", None), ("pop", None),
        ("push", 0x88),
        ("clr", None),
        ("pop", None),  # pop while empty -> ignored
        ("push", 0xA5), ("push", 0x5A),
        ("pop", None), ("pop", None),
    ]

    for idx, (op, val) in enumerate(ops):
        if op == "push":
            e.tx_push(val)
            await step_fifo(dut, wr_en=1, wr_data=val)
        elif op == "pop":
            was_empty = e.status()["tx_empty"]
            e.step()
            rtl_popped = await step_fifo(dut, rd_en=1)
            if not was_empty:
                assert rtl_popped == e.osr, (
                    f"op {idx}: rtl_popped={rtl_popped:#x} != model osr={e.osr:#x}"
                )
            else:
                assert rtl_popped == 0x00
        else:
            e.write_config(0, 0x80, 0, 0)
            await step_fifo(dut, clr=1)

        st = e.status()
        assert int(dut.fifo_full.value) == st["tx_full"], f"op {idx}: full mismatch"
        assert int(dut.fifo_empty.value) == st["tx_empty"], f"op {idx}: empty mismatch"
