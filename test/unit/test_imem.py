# SPDX-FileCopyrightText: © 2026 Digant Panara
# SPDX-License-Identifier: Apache-2.0

import os
import random
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge, Timer

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from model.emulator import Emulator  # noqa: E402


async def init_imem_tb(dut):
    """Initialize all wrapper inputs cleanly (no reset on imem itself)."""
    dut.rst_n.value = 1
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
    await FallingEdge(dut.clk)


async def write_word(dut, addr, data):
    """Perform a single synchronous write to imem[addr] <= data."""
    dut.imem_we.value = 1
    dut.imem_waddr.value = addr
    dut.imem_wdata.value = data
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.imem_we.value = 0


async def read_word(dut, addr):
    """Drive raddr combinationally and read rdata without needing a clock edge."""
    dut.imem_raddr.value = addr
    await Timer(1, unit="ns")
    val = dut.imem_rdata.value
    assert val.is_resolvable, f"imem[{addr}] has X/Z bits: {val}"
    return int(val)


@cocotb.test()
async def test_imem_write_read_all_64(dut):
    """Write all 64 words with distinct random 16-bit values and verify readback + no X/Z."""
    seed = 0x13E32026
    dut._log.info(f"test_imem_write_read_all_64 seed = {seed:#x}")
    print(f"test_imem_write_read_all_64 seed = {seed:#x}")
    rng = random.Random(seed)
    expected = rng.sample(range(0x10000), 64)

    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await init_imem_tb(dut)

    for addr, word in enumerate(expected):
        await write_word(dut, addr, word)

    for addr, word in enumerate(expected):
        got = await read_word(dut, addr)
        assert got == word, f"addr {addr}: got {got:#06x}, expected {word:#06x}"


@cocotb.test()
async def test_imem_single_write_preserves_others(dut):
    """Writing one address leaves all other 63 words unchanged."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await init_imem_tb(dut)

    base = [0xA000 + i for i in range(64)]
    for addr, word in enumerate(base):
        await write_word(dut, addr, word)

    target_addr = 27
    new_val = 0xDEAD
    await write_word(dut, target_addr, new_val)

    for addr in range(64):
        expected = new_val if addr == target_addr else base[addr]
        got = await read_word(dut, addr)
        assert got == expected, f"addr {addr}: got {got:#06x}, expected {expected:#06x}"


@cocotb.test()
async def test_imem_we_zero_ignores_writes(dut):
    """When we=0, toggling waddr and wdata across clocks changes nothing."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await init_imem_tb(dut)

    initial = [0x1100 ^ (i * 0x0103) for i in range(64)]
    for addr, word in enumerate(initial):
        await write_word(dut, addr, word)

    dut.imem_we.value = 0
    for addr in range(64):
        dut.imem_waddr.value = addr
        dut.imem_wdata.value = 0xFFFF ^ addr
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)

    for addr, word in enumerate(initial):
        got = await read_word(dut, addr)
        assert got == word, f"addr {addr} corrupted with we=0: got {got:#06x}, exp {word:#06x}"


@cocotb.test()
async def test_imem_overwrite(dut):
    """Overwriting the same address returns the latest value."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await init_imem_tb(dut)

    await write_word(dut, 13, 0xCAFE)
    assert await read_word(dut, 13) == 0xCAFE
    await write_word(dut, 13, 0xBEEF)
    assert await read_word(dut, 13) == 0xBEEF


@cocotb.test()
async def test_imem_read_during_write_same_addr(dut):
    """Read-during-write at same address yields OLD value before posedge, NEW value after."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await init_imem_tb(dut)

    await write_word(dut, 9, 0x1234)

    # Set up same-address write alongside read before the rising edge.
    dut.imem_raddr.value = 9
    dut.imem_waddr.value = 9
    dut.imem_wdata.value = 0x5678
    dut.imem_we.value = 1
    await ReadOnly()
    assert int(dut.imem_rdata.value) == 0x1234, "before posedge, rdata must be OLD value"

    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.imem_we.value = 0
    await ReadOnly()
    assert int(dut.imem_rdata.value) == 0x5678, "after posedge, rdata must be NEW value"


@cocotb.test()
async def test_imem_combinational_read(dut):
    """Changing raddr updates rdata without a clock edge (settled via Timer only)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await init_imem_tb(dut)

    samples = {3: 0xA001, 42: 0xB002, 63: 0xC003}
    for addr, word in samples.items():
        await write_word(dut, addr, word)

    # Cycle raddr purely between clock edges (no RisingEdge between reads).
    for addr, word in ((3, 0xA001), (42, 0xB002), (63, 0xC003), (3, 0xA001)):
        dut.imem_raddr.value = addr
        await Timer(1, unit="ns")
        assert dut.imem_rdata.value.is_resolvable
        assert int(dut.imem_rdata.value) == word


@cocotb.test()
async def test_imem_randomized_reference(dut):
    """2000 cycles of random we/waddr/wdata/raddr against a Python list reference."""
    seed = 0x7A4D1664
    dut._log.info(f"test_imem_randomized_reference seed = {seed:#x}")
    print(f"test_imem_randomized_reference seed = {seed:#x}")
    rng = random.Random(seed)

    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await init_imem_tb(dut)

    ref = [None] * 64
    for cyc in range(2000):
        we = rng.randint(0, 1)
        waddr = rng.randrange(0, 64)
        wdata = rng.randrange(0, 0x10000)
        raddr = rng.randrange(0, 64)

        dut.imem_we.value = we
        dut.imem_waddr.value = waddr
        dut.imem_wdata.value = wdata
        dut.imem_raddr.value = raddr

        await ReadOnly()
        if ref[raddr] is not None:
            assert dut.imem_rdata.value.is_resolvable, f"cycle {cyc}: unresolvable pre-edge"
            assert int(dut.imem_rdata.value) == ref[raddr], (
                f"cycle {cyc} pre-edge addr {raddr}: got {int(dut.imem_rdata.value):#06x}, "
                f"expected {ref[raddr]:#06x}"
            )

        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)
        if we:
            ref[waddr] = wdata

        if ref[raddr] is not None:
            assert dut.imem_rdata.value.is_resolvable, f"cycle {cyc}: unresolvable post-edge"
            assert int(dut.imem_rdata.value) == ref[raddr], (
                f"cycle {cyc} post-edge addr {raddr}: got {int(dut.imem_rdata.value):#06x}, "
                f"expected {ref[raddr]:#06x}"
            )


@cocotb.test()
async def test_model_vs_rtl_imem(dut):
    """Load identical 64 words into Emulator (load_imem) and RTL imem; compare all 64."""
    rng = random.Random(0xC0DE1100)
    words = [rng.randrange(0, 0x10000) for _ in range(64)]

    e = Emulator(trace=False)
    e.run_en = False
    for addr, word in enumerate(words):
        assert e.load_imem(addr, word)

    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await init_imem_tb(dut)
    for addr, word in enumerate(words):
        await write_word(dut, addr, word)

    for addr in range(64):
        got = await read_word(dut, addr)
        assert got == e.imem[addr], (
            f"addr {addr}: rtl={got:#06x} != model={e.imem[addr]:#06x}"
        )
