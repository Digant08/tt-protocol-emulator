# SPDX-FileCopyrightText: © 2026 Digant Panara
# SPDX-License-Identifier: Apache-2.0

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


async def reset_dut(dut, clk_div=0, sync_d=0, en=1, cycles=3):
    """Hold synchronous reset low for `cycles` clocks, then release on falling edge."""
    dut.rst_n.value = 0
    dut.clr.value = 0
    dut.en.value = en
    dut.clk_div.value = clk_div
    dut.sync_d.value = sync_d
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


async def step_cycle(dut):
    """Let combinational inputs settle, sample tick before posedge, clock once."""
    await ReadOnly()
    tick_before_edge = int(dut.tick.value)
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    return tick_before_edge


@cocotb.test()
async def test_prescaler_periods(dut):
    """For clk_div in [0, 1, 2, 5, 255], ticks occur on clocks N+1, 2*(N+1), ..., 6*(N+1)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    for clk_div in (0, 1, 2, 5, 255):
        await reset_dut(dut, clk_div=clk_div)
        period = clk_div + 1
        ticks = []
        for clk_idx in range(1, 6 * period + 1):
            t = await step_cycle(dut)
            if t:
                ticks.append(clk_idx)
        expected = [k * period for k in range(1, 7)]
        assert ticks == expected, f"clk_div={clk_div}: got {ticks}, expected {expected}"


@cocotb.test()
async def test_prescaler_clr_restarts(dut):
    """Pulsing clr mid-count clears cnt and restarts first-tick timing at N+1."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    clk_div = 4
    await reset_dut(dut, clk_div=clk_div)

    # Advance 3 clocks (cnt becomes 3, no tick yet).
    for _ in range(3):
        t = await step_cycle(dut)
        assert t == 0

    # Assert clr for 1 clock edge -> cnt cleared to 0.
    dut.clr.value = 1
    await step_cycle(dut)
    dut.clr.value = 0

    # Sequence restarts: ticks at clocks 5 and 10 after clr deasserted.
    ticks = []
    for clk_idx in range(1, 11):
        t = await step_cycle(dut)
        if t:
            ticks.append(clk_idx)
    assert ticks == [5, 10], f"after clr: got {ticks}, expected [5, 10]"


@cocotb.test()
async def test_prescaler_lower_clk_div_mid_run(dut):
    """Lowering clk_div from 200 to 3 while cnt > 3 ticks within 1 clock, then period 4."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    await reset_dut(dut, clk_div=200)
    for _ in range(10):
        t = await step_cycle(dut)
        assert t == 0

    # cnt is now 10 (> 3). Lower clk_div to 3 before the next rising edge.
    dut.clk_div.value = 3
    ticks = []
    for clk_idx in range(1, 14):
        t = await step_cycle(dut)
        if t:
            ticks.append(clk_idx)
    assert ticks[0] == 1, f"expected immediate tick on clock 1, got {ticks}"
    assert ticks == [1, 5, 9, 13], f"expected period 4 after immediate tick, got {ticks}"


@cocotb.test()
async def test_prescaler_reset_and_clr_preserves_clk_div(dut):
    """rst_n low clears cnt; clr alone restarts count without changing clk_div cadence."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    await reset_dut(dut, clk_div=3)
    # Run 2 clocks -> cnt = 2.
    for _ in range(2):
        assert await step_cycle(dut) == 0

    # Hold rst_n low for 2 clocks -> counter cleared, then release.
    dut.rst_n.value = 0
    await step_cycle(dut)
    await step_cycle(dut)
    dut.rst_n.value = 1

    # First tick must be on clock 4 after reset release.
    ticks = [i for i in range(1, 9) if await step_cycle(dut)]
    assert ticks == [4, 8], f"after rst_n: got {ticks}"

    # Advance 1 clock (cnt = 1), pulse clr, verify clk_div=3 cadence still gives period 4.
    assert await step_cycle(dut) == 0
    dut.clr.value = 1
    await step_cycle(dut)
    dut.clr.value = 0
    ticks_after_clr = [i for i in range(1, 9) if await step_cycle(dut)]
    assert ticks_after_clr == [4, 8], f"after clr: got {ticks_after_clr}"


@cocotb.test()
async def test_sync2_two_clock_latency_per_bit(dut):
    """Each bit 0..11 independently propagates from d to q in exactly 2 clocks."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await reset_dut(dut, sync_d=0)

    for b in range(12):
        val = 1 << b
        dut.sync_d.value = val
        # Clock 1: m captures val, q still holds 0.
        await step_cycle(dut)
        assert int(dut.sync_q.value) == 0, f"bit {b} appeared too early (1 clock)"
        # Clock 2: q captures m == val.
        await step_cycle(dut)
        assert int(dut.sync_q.value) == val, f"bit {b} missing after 2 clocks"

        # Return bit to 0 and verify falling transition also takes 2 clocks.
        dut.sync_d.value = 0
        await step_cycle(dut)
        assert int(dut.sync_q.value) == val, f"bit {b} cleared too early (1 clock)"
        await step_cycle(dut)
        assert int(dut.sync_q.value) == 0, f"bit {b} did not clear after 2 clocks"


@cocotb.test()
async def test_sync2_reset_overrides_all_ones(dut):
    """Reset forces q=0 even with d=0xFFF; after release q follows d with 2-clock delay."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    await reset_dut(dut, sync_d=0xFFF, cycles=4)
    assert int(dut.sync_q.value) == 0

    # Release reset (already released at end of reset_dut) with d=0xFFF still driven:
    # clock 1 -> q=0 (stage m captured 0xFFF on clock 1); clock 2 -> q=0xFFF.
    await step_cycle(dut)
    assert int(dut.sync_q.value) == 0
    await step_cycle(dut)
    assert int(dut.sync_q.value) == 0xFFF

    # Assert rst_n low again while d=0xFFF -> q forced back to 0 on next clock edge.
    dut.rst_n.value = 0
    await step_cycle(dut)
    assert int(dut.sync_q.value) == 0

    # Release with d=0xA55 -> 2 clocks later q=0xA55.
    dut.rst_n.value = 1
    dut.sync_d.value = 0xA55
    await step_cycle(dut)
    assert int(dut.sync_q.value) == 0
    await step_cycle(dut)
    assert int(dut.sync_q.value) == 0xA55


@cocotb.test()
async def test_prescaler_pause_with_en(dut):
    """en=0 freezes cnt and forces tick=0; resuming keeps remaining clocks to next tick unchanged."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    await reset_dut(dut, clk_div=7, en=1)
    # Run 5 clocks (cnt reaches 5; 3 clocks remain until tick at clk 8).
    for _ in range(5):
        assert await step_cycle(dut) == 0

    # Pause for 10 clocks: tick stays 0 and cnt stays frozen at 5.
    dut.en.value = 0
    for _ in range(10):
        assert await step_cycle(dut) == 0

    # Resume: tick occurs on the 3rd clock after resume (clocks 1,2 -> 0; clock 3 -> 1), then +8.
    dut.en.value = 1
    ticks = [i for i in range(1, 12) if await step_cycle(dut)]
    assert ticks == [3, 11], f"after pause: got {ticks}, expected [3, 11]"

    # After clock 11 tick, cnt == 0. Run 7 clocks -> cnt == 7 (== clk_div).
    for _ in range(7):
        assert await step_cycle(dut) == 0
    dut.en.value = 0
    for _ in range(4):
        assert await step_cycle(dut) == 0
    dut.en.value = 1
    assert await step_cycle(dut) == 1


@cocotb.test()
async def test_model_vs_rtl_prescaler_and_sync2(dut):
    """Drive identical clk_div, random en/run_en, and 12-bit input stream into Emulator and RTL."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    e = Emulator(trace=False)
    e.run_en = False
    for addr in range(64):
        assert e.load_imem(addr, 0x000F)  # nop: advances pc by 1 on every _tick()
    e.write_config(clk_div=3, ctrl=0, od_mask=0, side_cfg=0)

    await reset_dut(dut, clk_div=3, sync_d=0, en=1)

    rng = random.Random(20261208)
    div_changes = {0: 3, 10: 1, 22: 2, 35: 0, 48: 4}

    for clk_idx in range(70):
        if clk_idx in div_changes:
            e.clk_div = div_changes[clk_idx]
            dut.clk_div.value = div_changes[clk_idx]
        en_val = rng.choice([0, 1, 1])
        din = rng.randrange(0, 1 << 12)

        e.run_en = bool(en_val)
        dut.en.value = en_val
        dut.sync_d.value = din

        prev_pc = e.pc
        e.step(io_in=din & 0xFF, pin_in=(din >> 8) & 0xF)
        model_tick = int(e.pc != prev_pc)

        rtl_tick = await step_cycle(dut)
        assert rtl_tick == model_tick, (
            f"clock {clk_idx}: rtl_tick={rtl_tick} != model_tick={model_tick}"
        )
        assert int(dut.sync_q.value) == e.sync2, (
            f"clock {clk_idx}: rtl sync_q={int(dut.sync_q.value):#x} != model sync2={e.sync2:#x}"
        )
