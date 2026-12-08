# SPDX-FileCopyrightText: © 2026 Digant Panara
# SPDX-License-Identifier: Apache-2.0

import os
import random
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, ReadWrite, RisingEdge

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from model.emulator import Emulator  # noqa: E402
from tests_py.test_golden import (  # noqa: E402
    I2cSlave,
    SpiSlave,
    bit,
    decode_uart,
    read as read_prog,
)
from tools.asm import assemble  # noqa: E402

NOP_WORD = 0xE000


async def init_and_reset_seq(dut, clk_div=0, side_cfg=0, od_mask=0, jmp_pin_sel=0):
    """Hold seq subsystem in reset, initialize all wrapper inputs, release on falling edge."""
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

    dut.seq_rst_n.value = 0
    dut.seq_soft_reset.value = 0
    dut.seq_run_en.value = 0
    dut.seq_clk_div.value = clk_div
    dut.seq_side_cfg.value = side_cfg
    dut.seq_jmp_pin_sel.value = jmp_pin_sel
    dut.seq_od_mask.value = od_mask
    dut.seq_pin_raw.value = 0
    dut.seq_imem_we.value = 0
    dut.seq_imem_waddr.value = 0
    dut.seq_imem_wdata.value = 0
    dut.seq_host_tx_wr_en.value = 0
    dut.seq_host_tx_wr_data.value = 0
    dut.seq_host_rx_rd_en.value = 0

    for _ in range(3):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.seq_rst_n.value = 1


async def load_imem_both(dut, emu, words):
    """Write all 64 IMEM slots in both RTL imem and Python Emulator (fills unused with NOP)."""
    padded = list(words) + [NOP_WORD] * (64 - len(words))
    assert len(padded) == 64
    prev_run = emu.run_en
    emu.run_en = False
    dut.seq_run_en.value = 0
    for addr, word in enumerate(padded):
        assert emu.load_imem(addr, word)
        dut.seq_imem_we.value = 1
        dut.seq_imem_waddr.value = addr
        dut.seq_imem_wdata.value = word
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)
    dut.seq_imem_we.value = 0
    emu.run_en = prev_run


async def step_rtl(dut):
    """Clock one cycle and settle on falling edge."""
    await ReadOnly()
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)


def read_rtl_state(dut):
    return (
        int(dut.seq_pc.value),
        int(dut.seq_io_val.value),
        int(dut.seq_io_oe.value),
        int(dut.seq_pout.value),
    )


def read_composed_io(dut, od_mask=None):
    """Return open-drain composed (io_out, io_oe, pout) from raw RTL sequencer outputs."""
    od = int(dut.seq_od_mask.value) if od_mask is None else od_mask
    io_val = int(dut.seq_io_val.value)
    io_oe = int(dut.seq_io_oe.value)
    pout = int(dut.seq_pout.value)
    comp_out = io_val & (~od & 0xFF)
    comp_oe = ((io_oe & (~od & 0xFF)) | ((~io_val & 0xFF) & od)) & 0xFF
    return (comp_out, comp_oe, pout)


def assert_matches_model(dut, emu, ctx="", full_dbg=False):
    rtl = read_rtl_state(dut)
    mod = (emu.pc, emu.pin_val, emu.oe, emu.pout)
    assert rtl == mod, f"{ctx}: RTL(pc,io_val,io_oe,pout)={rtl} != model={mod}"
    # Also verify open-drain composed io_out/io_oe match Emulator properties
    rtl_io_out, rtl_io_oe, _ = read_composed_io(dut)
    assert (rtl_io_out, rtl_io_oe) == (emu.io_out, emu.io_oe), (
        f"{ctx}: composed OD mismatch"
    )
    if full_dbg:
        rtl_dbg = (
            int(dut.seq_x.value),
            int(dut.seq_y.value),
            int(dut.seq_osr.value),
            int(dut.seq_isr.value),
            int(dut.seq_bit_idx.value),
            int(dut.seq_delay_left.value),
        )
        mod_dbg = (emu.x, emu.y, emu.osr, emu.isr, emu.bit_idx, emu.delay_left)
        assert rtl_dbg == mod_dbg, f"{ctx}: RTL dbg={rtl_dbg} != model={mod_dbg}"


@cocotb.test()
async def test_seq_stage1_set_and_delays(dut):
    """SET on IO0/IO7/POUT0/POUT3/12..15, SET oe (respecting od_mask), delays 0/1/5, clk_div 0 & 3."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    prog = assemble("""
        set IO0, 0           ; pc 0: io_val bit0 -> 0
        set IO7, 0 1         ; pc 1: io_val bit7 -> 0, delay 1 (2 ticks)
        set POUT0, 1 5       ; pc 2: pout bit0 -> 1, delay 5 (6 ticks)
        set POUT3, 1         ; pc 3: pout bit3 -> 1
        set oe IO0, 1        ; pc 4: io_oe bit0 -> 1
        set oe IO2, 1        ; pc 5: blocked by od_mask bit2=1
        set oe IO7, 1        ; pc 6: io_oe bit7 -> 1
    """)
    # Append raw SET value on pin 12 and pin 15 (no-ops) and SET oe on POUT0 (pin 8, no-op)
    words = prog.words + [
        (0 << 13) | 0x0C,           # set pin12, 0
        (0 << 13) | 0x4F,           # set pin15, 1
        (0 << 13) | (1 << 7) | (1 << 6) | 8,  # set oe POUT0, 1 (ignored)
    ]

    for clk_div in (0, 3):
        emu = Emulator(trace=False)
        await init_and_reset_seq(dut, clk_div=clk_div, od_mask=0x04)
        await load_imem_both(dut, emu, words)
        emu.write_config(clk_div=clk_div, ctrl=0, od_mask=0x04, side_cfg=0)
        emu.run_en = True
        dut.seq_run_en.value = 1

        for cyc in range(25 * (clk_div + 1)):
            emu.step()
            await step_rtl(dut)
            assert_matches_model(dut, emu, f"clk_div={clk_div} cyc={cyc}")

        assert int(dut.seq_io_val.value) == 0x7E
        assert int(dut.seq_io_oe.value) == 0x81
        assert int(dut.seq_pout.value) == 0x9


@cocotb.test()
async def test_seq_stage1_sideset_and_conflict(dut):
    """Side-set N=1,2,3 across bases 0,5,9 and 11 (overflow >=12), conflict win, side_en=0."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    cases = [
        # (words, side_cfg)
        (assemble(".side_set 1 0\nset IO0, 1 side 0\nnop\nset IO0, 0 side 1").words, 0x01),
        (assemble(".side_set 2 5\nset IO5, 1 side 0b10\nnop 1\nset IO6, 0 side 0b11").words, 0x52),
        (assemble(".side_set 3 9\nset POUT1, 1 side 0b010\nnop side 0b111").words, 0x93),
        # Raw SPI side_cfg=0xB2 (base=11, N=2): pin11=POUT3 updated, pin12 ignored
        (
            [
                (0 << 13) | (0b1_11_00 << 8) | 0x0B,  # set POUT3,0 side 0b11 (side wins -> POUT3=1)
                (7 << 13) | (0b1_00_00 << 8) | 0x00,  # nop side 0b00 (-> POUT3=0)
            ],
            0xB2,
        ),
    ]
    for words, side_cfg in cases:
        emu = Emulator(trace=False)
        await init_and_reset_seq(dut, clk_div=1, side_cfg=side_cfg)
        await load_imem_both(dut, emu, words)
        emu.write_config(clk_div=1, ctrl=0, od_mask=0, side_cfg=side_cfg)
        emu.run_en = True
        dut.seq_run_en.value = 1

        for cyc in range(20):
            emu.step()
            await step_rtl(dut)
            assert_matches_model(dut, emu, f"side_cfg={side_cfg:#x} cyc={cyc}")


@cocotb.test()
async def test_seq_stage1_run_en_pause(dut):
    """run_en=0 freezes pc, delay_left, prescaler, and outputs; resumes cleanly."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    prog = assemble("""
        set IO0, 0 2
        set IO1, 0 1
        set POUT2, 1
    """)
    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=2)
    await load_imem_both(dut, emu, prog.words)
    emu.write_config(clk_div=2, ctrl=0, od_mask=0, side_cfg=0)

    for cyc in range(30):
        en = 0 if 5 <= cyc < 14 else 1
        emu.run_en = bool(en)
        dut.seq_run_en.value = en
        emu.step()
        await step_rtl(dut)
        if 5 <= cyc < 14:
            # Verify state stays frozen while paused
            if cyc == 5:
                frozen = read_rtl_state(dut) + (int(dut.seq_delay_left.value),)
            else:
                assert read_rtl_state(dut) + (int(dut.seq_delay_left.value),) == frozen
        assert_matches_model(dut, emu, f"pause cyc={cyc}")


@cocotb.test()
async def test_seq_stage1_soft_reset(dut):
    """soft_reset clears pc/delay_left/io_val/io_oe/pout while keeping IMEM and config."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    prog = assemble("""
        set IO0, 0 5
        set oe IO0, 1
        set POUT1, 1
    """)
    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=1, side_cfg=0x41, od_mask=0x80)
    await load_imem_both(dut, emu, prog.words)
    emu.write_config(clk_div=1, ctrl=0x03, od_mask=0x80, side_cfg=0x41)
    emu.run_en = True
    dut.seq_run_en.value = 1

    # Step until inside delay of instruction 0 (pc=1, delay_left>0, io_val bit0=0)
    for _ in range(4):
        emu.step()
        await step_rtl(dut)
    assert int(dut.seq_pc.value) == 1 and int(dut.seq_delay_left.value) > 0

    # Pulse soft_reset for 1 clock
    emu.write_config(clk_div=1, ctrl=0x83, od_mask=0x80, side_cfg=0x41)
    dut.seq_soft_reset.value = 1
    await step_rtl(dut)
    dut.seq_soft_reset.value = 0

    assert read_rtl_state(dut) == (0, 0xFF, 0x00, 0x0)
    assert int(dut.seq_delay_left.value) == 0
    assert_matches_model(dut, emu, "after soft_reset")

    # Execution restarts cleanly from pc=0 using preserved IMEM and config
    for cyc in range(20):
        emu.step()
        await step_rtl(dut)
        assert_matches_model(dut, emu, f"post soft_reset cyc={cyc}")


@cocotb.test()
async def test_seq_stage1_pc_wrap(dut):
    """PC wraps cleanly from 63 back to 0."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    words = [NOP_WORD] * 63 + [assemble("set IO3, 0").words[0]]
    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=0)
    await load_imem_both(dut, emu, words)
    emu.write_config(clk_div=0, ctrl=0, od_mask=0, side_cfg=0)
    emu.run_en = True
    dut.seq_run_en.value = 1

    for cyc in range(70):
        emu.step()
        await step_rtl(dut)
        assert_matches_model(dut, emu, f"wrap cyc={cyc}")
    assert int(dut.seq_pc.value) == 6


@cocotb.test()
async def test_seq_stage1_random_model_comparison(dut):
    """3000 clocks x 3 seeds: random {SET, NOP(111)}, side_cfg, od_mask, clk_div 0..4, run_en."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    seeds = (0x51A9E101, 0x51A9E102, 0x51A9E103)
    for seed in seeds:
        dut._log.info(f"Stage 1 random comparison seed = {seed:#x}")
        print(f"Stage 1 random comparison seed = {seed:#x}")
        rng = random.Random(seed)

        clk_div = rng.randint(0, 4)
        side_n = rng.randint(0, 3)
        side_base = rng.randint(0, 15)
        side_cfg = (side_base << 4) | side_n
        od_mask = rng.randrange(0, 256)

        words = []
        for _ in range(64):
            op = rng.choice((0b000, 0b111))
            field = rng.randrange(0, 32)
            opr = rng.randrange(0, 256)
            words.append((op << 13) | (field << 8) | opr)

        emu = Emulator(trace=False)
        await init_and_reset_seq(dut, clk_div=clk_div, side_cfg=side_cfg, od_mask=od_mask)
        await load_imem_both(dut, emu, words)
        emu.write_config(clk_div=clk_div, ctrl=0, od_mask=od_mask, side_cfg=side_cfg)

        for cyc in range(3000):
            en = 0 if rng.random() < 0.15 else 1
            pin_raw = rng.randrange(0, 1 << 12)  # random unused pin inputs
            emu.run_en = bool(en)
            dut.seq_run_en.value = en
            dut.seq_pin_raw.value = pin_raw

            emu.step(io_in=pin_raw & 0xFF, pin_in=(pin_raw >> 8) & 0xF)
            await step_rtl(dut)
            assert_matches_model(dut, emu, f"seed={seed:#x} cyc={cyc}")


# --------------------------------------------------------------------- Stage 2
@cocotb.test()
async def test_seq_stage2_out_all_dests_counts_dirs(dut):
    """Test OUT across dest 0..15, counts 1..8, lsb/msb, delays 0..3, and X/Y 1-bit LSB."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    # Explicitly test 1-bit OUT to X and Y in both directions (clearing prior non-zero X/Y)
    emu = Emulator(trace=False)
    words = [
        (1 << 13) | (13 << 4) | (0 << 3) | 0,  # out x, 1, lsb (bit0=1 -> X=0x80)
        (1 << 13) | (14 << 4) | (1 << 3) | 0,  # out y, 1, msb (bit7=1 -> Y=0x01)
    ]
    await init_and_reset_seq(dut, clk_div=0)
    await load_imem_both(dut, emu, words)
    emu.write_config(clk_div=0, ctrl=0, od_mask=0, side_cfg=0)
    # Seed non-zero X, Y, OSR directly (MOV not implemented until Stage 3)
    emu.x, emu.y, emu.osr = 0xFF, 0xFF, 0x81
    dut.u_seq.dbg_x.value = 0xFF
    dut.u_seq.dbg_y.value = 0xFF
    dut.u_seq.dbg_osr.value = 0x81
    emu.run_en = True
    dut.seq_run_en.value = 1

    emu.step()
    await step_rtl(dut)
    assert int(dut.seq_x.value) == 0x80 and emu.x == 0x80
    assert_matches_model(dut, emu, "out x 1 lsb", full_dbg=True)

    # Reload OSR with bit7=1 (since lsb shift shifted 0 into OSR[7])
    emu.osr = 0x80
    dut.u_seq.dbg_osr.value = 0x80
    emu.step()
    await step_rtl(dut)
    assert int(dut.seq_y.value) == 0x01 and emu.y == 0x01
    assert_matches_model(dut, emu, "out y 1 msb", full_dbg=True)

    # Sweep all dest 0..15, counts 1..8, both dirs, delays 0..3
    rng = random.Random(0x00720001)
    prog_words = []
    for dest in range(16):
        n_m1 = dest % 8
        msb = (dest >> 1) & 1
        dly = dest % 4
        prog_words.append((1 << 13) | (dly << 8) | (dest << 4) | (msb << 3) | n_m1)
    # Also sweep remaining count/direction combos
    for n_m1 in range(8):
        for msb in (0, 1):
            dest = (n_m1 + msb * 3) % 16
            dly = (n_m1 + msb) % 4
            prog_words.append((1 << 13) | (dly << 8) | (dest << 4) | (msb << 3) | n_m1)

    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=1)
    await load_imem_both(dut, emu, prog_words)
    emu.write_config(clk_div=1, ctrl=0, od_mask=0, side_cfg=0)
    osr_init = 0xA5
    emu.osr = osr_init
    dut.u_seq.dbg_osr.value = osr_init
    emu.run_en = True
    dut.seq_run_en.value = 1

    for cyc in range(450):
        # Periodically reload OSR when an instruction finishes so bits stay varied
        if emu.bit_idx == 0 and emu.delay_left == 0 and emu.osr == 0 and emu.presc == 0:
            v = rng.randrange(1, 256)
            emu.osr = v
            dut.u_seq.dbg_osr.value = v
        emu.step()
        await step_rtl(dut)
        assert_matches_model(dut, emu, f"out sweep cyc={cyc}", full_dbg=True)


@cocotb.test()
async def test_seq_stage2_in_all_srcs_counts_dirs(dut):
    """Test IN across source 0..15 (12..15 read 0), counts 1..8, lsb/msb, delays 0..3."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    prog_words = []
    for src in range(16):
        n_m1 = (src * 3) % 8
        msb = src & 1
        dly = src % 4
        prog_words.append((2 << 13) | (dly << 8) | (src << 4) | (msb << 3) | n_m1)
    # Consecutive short INs to prove ISR does not clear between INs
    prog_words.append((2 << 13) | (0 << 4) | (1 << 3) | 3)  # in IO0, 4, msb
    prog_words.append((2 << 13) | (8 << 4) | (1 << 3) | 3)  # in PIN0, 4, msb

    rng = random.Random(0x14200002)
    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=0)
    await load_imem_both(dut, emu, prog_words)
    emu.write_config(clk_div=0, ctrl=0, od_mask=0, side_cfg=0)
    emu.run_en = True
    dut.seq_run_en.value = 1

    for cyc in range(250):
        pin_raw = rng.randrange(0, 1 << 12)
        dut.seq_pin_raw.value = pin_raw
        emu.step(io_in=pin_raw & 0xFF, pin_in=(pin_raw >> 8) & 0xF)
        await step_rtl(dut)
        assert_matches_model(dut, emu, f"in sweep cyc={cyc}", full_dbg=True)


@cocotb.test()
async def test_seq_stage2_sideset_per_bit_and_soft_reset(dut):
    """Multi-bit OUT/IN with delay+side-set per bit, plus soft_reset mid-OUT clearing bit_idx."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    prog = assemble("""
        .side_set 1 1
        out IO1, 4, lsb side 1 1   ; conflict on IO1: side-set wins (1) on all 4 bits; 2 ticks/bit
        in  IO0, 4, msb side 0 2   ; 3 ticks/bit, side-set sets IO1=0 every bit
    """)
    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=0, side_cfg=prog.side_cfg)
    await load_imem_both(dut, emu, prog.words)
    emu.write_config(clk_div=0, ctrl=0, od_mask=0, side_cfg=prog.side_cfg)
    emu.osr = 0x00  # would drive IO1=0 without side-set conflict win
    dut.u_seq.dbg_osr.value = 0x00
    emu.run_en = True
    dut.seq_run_en.value = 1

    # Verify first 4*2 = 8 clocks keep IO1=1 (side wins), pc advances only after bit 3
    for cyc in range(8):
        dut.seq_pin_raw.value = cyc & 1
        emu.step(io_in=cyc & 1)
        await step_rtl(dut)
        assert int(dut.seq_io_val.value) & 0x02 == 0x02
        assert_matches_model(dut, emu, f"sideset bit cyc={cyc}", full_dbg=True)
    assert int(dut.seq_pc.value) == 1

    # Now run 4 clocks into IN (pc=1, bit_idx>0), then reset and verify soft_reset mid-OUT
    for cyc in range(4):
        emu.step(io_in=1)
        await step_rtl(dut)
        assert_matches_model(dut, emu, f"in side cyc={cyc}", full_dbg=True)

    # Soft reset mid multi-bit OUT
    emu.write_config(clk_div=0, ctrl=0x80, od_mask=0, side_cfg=prog.side_cfg)
    dut.seq_soft_reset.value = 1
    await step_rtl(dut)
    dut.seq_soft_reset.value = 0
    assert_matches_model(dut, emu, "soft_reset clearing bit_idx", full_dbg=True)

    emu.osr = 0x55
    dut.u_seq.dbg_osr.value = 0x55
    for cyc in range(3):
        emu.step()
        await step_rtl(dut)
        assert_matches_model(dut, emu, f"mid-out pre soft_reset {cyc}", full_dbg=True)
    assert int(dut.seq_bit_idx.value) > 0

    emu.write_config(clk_div=0, ctrl=0x80, od_mask=0, side_cfg=prog.side_cfg)
    dut.seq_soft_reset.value = 1
    await step_rtl(dut)
    dut.seq_soft_reset.value = 0
    assert int(dut.seq_bit_idx.value) == 0 and int(dut.seq_pc.value) == 0
    assert_matches_model(dut, emu, "mid-out post soft_reset", full_dbg=True)


@cocotb.test()
async def test_seq_stage2_random_model_comparison(dut):
    """3000 clocks x 3 seeds: random {SET, OUT, IN, NOP(111)} with full debug state compare."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    seeds = (0x51A9E201, 0x51A9E202, 0x51A9E203)
    for seed in seeds:
        dut._log.info(f"Stage 2 random comparison seed = {seed:#x}")
        print(f"Stage 2 random comparison seed = {seed:#x}")
        rng = random.Random(seed)

        clk_div = rng.randint(0, 4)
        side_n = rng.randint(0, 3)
        side_base = rng.randint(0, 15)
        side_cfg = (side_base << 4) | side_n
        od_mask = rng.randrange(0, 256)

        words = []
        for _ in range(64):
            op = rng.choice((0b000, 0b001, 0b010, 0b111))
            field = rng.randrange(0, 32)
            opr = rng.randrange(0, 256)
            words.append((op << 13) | (field << 8) | opr)

        emu = Emulator(trace=False)
        await init_and_reset_seq(dut, clk_div=clk_div, side_cfg=side_cfg, od_mask=od_mask)
        await load_imem_both(dut, emu, words)
        emu.write_config(clk_div=clk_div, ctrl=0, od_mask=od_mask, side_cfg=side_cfg)

        init_osr = rng.randrange(1, 256)
        emu.osr = init_osr
        dut.u_seq.dbg_osr.value = init_osr

        for cyc in range(3000):
            en = 0 if rng.random() < 0.15 else 1
            pin_raw = rng.randrange(0, 1 << 12)
            emu.run_en = bool(en)
            dut.seq_run_en.value = en
            dut.seq_pin_raw.value = pin_raw

            # Refill OSR cleanly when idle between instructions if depleted
            if emu.osr == 0 and emu.bit_idx == 0 and emu.delay_left == 0 and rng.random() < 0.25:
                v = rng.randrange(1, 256)
                emu.osr = v
                dut.u_seq.dbg_osr.value = v

            emu.step(io_in=pin_raw & 0xFF, pin_in=(pin_raw >> 8) & 0xF)
            await step_rtl(dut)
            assert_matches_model(dut, emu, f"stage2 seed={seed:#x} cyc={cyc}", full_dbg=True)


# --------------------------------------------------------------------- Stage 3
async def step_system(dut, emu, run_en=1, pin_raw=0, tx_wr=0, tx_byte=0, rx_rd=0,
                      soft_rst=0, clk_div=0, jmp_pin_sel=0, od_mask=0, side_cfg=0):
    """Advance one clock in both RTL (with wired TX/RX FIFOs) and Emulator; compare all state."""
    dut.seq_run_en.value = run_en
    dut.seq_pin_raw.value = pin_raw
    dut.seq_host_tx_wr_en.value = tx_wr
    dut.seq_host_tx_wr_data.value = tx_byte
    dut.seq_host_rx_rd_en.value = rx_rd
    dut.seq_soft_reset.value = soft_rst

    await ReadOnly()
    pre_rx_data = int(dut.seq_rx_rd_data.value)
    was_tx_full = (len(emu.tx) == 8)
    was_rx_empty = (len(emu.rx) == 0)

    if soft_rst:
        # On soft_reset clock: sync2 still shifts pin_raw, then core/FIFOs reset
        emu.run_en = False
        emu.step(io_in=pin_raw & 0xFF, pin_in=(pin_raw >> 8) & 0xF)
        emu.write_config(clk_div, 0x80 | jmp_pin_sel, od_mask, side_cfg)
        mod_popped = None
    else:
        emu.run_en = bool(run_en)
        emu.step(io_in=pin_raw & 0xFF, pin_in=(pin_raw >> 8) & 0xF)
        if tx_wr and not was_tx_full:
            emu.tx_push(tx_byte)
        mod_popped = emu.rx_pop() if (rx_rd and not was_rx_empty) else None

    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.seq_host_tx_wr_en.value = 0
    dut.seq_host_rx_rd_en.value = 0
    dut.seq_soft_reset.value = 0
    await ReadWrite()

    if rx_rd and not soft_rst:
        exp_pop = 0x00 if mod_popped is None else mod_popped
        assert pre_rx_data == exp_pop, (
            f"popped RX mismatch: rtl={pre_rx_data:#x} != model={exp_pop:#x}"
        )

    assert_matches_model(dut, emu, "step_system", full_dbg=True)
    st = emu.status()
    assert int(dut.seq_tx_full.value) == st["tx_full"], "tx_full mismatch"
    assert int(dut.seq_tx_empty.value) == st["tx_empty"], "tx_empty mismatch"
    assert int(dut.seq_rx_full.value) == st["rx_full"], "rx_full mismatch"
    assert int(dut.seq_rx_empty.value) == (1 - st["rx_valid"]), "rx_empty mismatch"
    return mod_popped


@cocotb.test()
async def test_seq_stage3_jumps_all_conditions(dut):
    """Test all JMPA (always, x--, y--, txe) and JMPB (pin, npin, xnz, xz) conditions."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    # Part A: JMPA x-- with counts 0, 1, 5 and wrap 0->255; y-- with 0, 1, 5, 255
    prog = assemble("""
        mov x, 0
    lx0: jmp x--, lx0        ; x==0 -> not taken, x wraps to 255
        mov x, 1
    lx1: jmp x--, lx1        ; x==1 -> taken once (x=0), then falls through (x=255)
        mov x, 5
    lx5: jmp x--, lx5        ; spins 5 times, falls through with x=255
        pull                 ; load 255 from TX FIFO -> OSR -> Y
        out y, 8, msb
    ly255: jmp y--, ly255    ; spins 255 times, falls through with y=255
        mov y, 1
    ly1: jmp y--, ly1        ; taken once, falls through with y=255
    chk_txe:
        jmp txe, txe_taken
        set IO0, 0
        jmp always, done
    txe_taken:
        set IO1, 0
    done:
        jmp always, done
    """)
    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=0)
    await load_imem_both(dut, emu, prog.words)
    emu.write_config(clk_div=0, ctrl=0, od_mask=0, side_cfg=0)

    # Push 255 for Y=255 test, plus a second byte later to test txe not-taken
    await step_system(dut, emu, run_en=0, tx_wr=1, tx_byte=255)
    for cyc in range(300):
        await step_system(dut, emu, run_en=1)
    assert (int(dut.seq_io_val.value) & 0x03) == 0x01  # txe_taken ran (IO1=0, IO0=1)

    # Now verify txe NOT taken when TX FIFO is non-empty
    await step_system(dut, emu, run_en=0, soft_rst=1)
    await step_system(dut, emu, run_en=0, tx_wr=1, tx_byte=5)
    await step_system(dut, emu, run_en=0, tx_wr=1, tx_byte=99)  # leaves 99 in TX at chk_txe
    for cyc in range(35):
        await step_system(dut, emu, run_en=1)
    assert (int(dut.seq_io_val.value) & 0x03) == 0x02  # IO0=0 (txe not taken)

    # Part B: JMPB (pin, npin, xnz, xz) across jmp_pin_sel 0..11 and 12..15 (reads 0)
    prog_b = assemble("""
        mov x, 0
        jmp xz, is_z         ; taken when x==0
        set IO0, 0
    is_z:
        mov x, 1
        jmp xnz, is_nz       ; taken when x!=0
        set IO1, 0
    is_nz:
        jmp pin, pin_hi      ; depends on jmp_pin_sel
        set IO2, 0
    pin_hi:
        jmp npin, pin_lo
        set IO3, 0
    pin_lo:
        jmp always, pin_lo 1 ; side-set/delay check on jump
    """)
    for sel in list(range(12)) + [12, 15]:
        for pin_level in (0, 1):
            emu = Emulator(trace=False)
            await init_and_reset_seq(dut, clk_div=0, jmp_pin_sel=sel)
            await load_imem_both(dut, emu, prog_b.words)
            emu.write_config(clk_div=0, ctrl=sel, od_mask=0, side_cfg=0)
            pin_raw = (pin_level << sel) if sel < 12 else 0xFFF  # ids 12..15 read 0 even if all 1s
            for cyc in range(15):
                await step_system(dut, emu, run_en=1, pin_raw=pin_raw, jmp_pin_sel=sel)
            # sel 12..15 always read 0 -> IO2=0 (pin_hi skipped), IO3=1 (pin_lo taken)
            exp_pin_val = pin_level if sel < 12 else 0
            if exp_pin_val:
                assert (int(dut.seq_io_val.value) & 0x0C) == 0x04  # IO2=1, IO3=0
            else:
                assert (int(dut.seq_io_val.value) & 0x0C) == 0x08  # IO2=0, IO3=1


@cocotb.test()
async def test_seq_stage3_wait_and_stalls_with_sideset(dut):
    """WAIT 0/1 on IO/PIN/12..15 with changing pins, side-set on stall ticks, and soft_reset."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    prog = assemble("""
        .side_set 1 0
        wait 1, PIN2 side 1 2   ; stalls with IO0=1 until PIN2==1, then 2-tick delay
        wait 0, IO4  side 0 1   ; stalls with IO0=0 until IO4==0, then 1-tick delay
        set IO7, 0
    end: jmp always, end
    """)
    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=1, side_cfg=prog.side_cfg)
    await load_imem_both(dut, emu, prog.words)
    emu.write_config(clk_div=1, ctrl=0, od_mask=0, side_cfg=prog.side_cfg)

    rng = random.Random(0x4A1757A1)
    for cyc in range(40):
        # PIN2 is bit 10 of 12-bit pin_raw; IO4 is bit 4
        pin_raw = (1 << 4) if cyc < 8 else rng.randrange(0, 1 << 12)
        if cyc >= 12 and cyc < 20:
            pin_raw |= (1 << 10)  # drive PIN2 high so first wait completes
        if cyc >= 22:
            pin_raw &= ~(1 << 4)  # drive IO4 low so second wait completes
        await step_system(dut, emu, run_en=1, pin_raw=pin_raw, clk_div=1, side_cfg=prog.side_cfg)

    # Verify soft_reset during a WAIT stall (wait 1, pin15 stalls forever with side 1)
    stall_prog = [(3 << 13) | (0b1_1_000 << 8) | (1 << 7) | 15]
    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=0, side_cfg=prog.side_cfg)
    await load_imem_both(dut, emu, stall_prog)
    emu.write_config(clk_div=0, ctrl=0, od_mask=0, side_cfg=prog.side_cfg)
    for _ in range(5):
        await step_system(dut, emu, run_en=1, pin_raw=0xFFF, side_cfg=prog.side_cfg)
    assert int(dut.seq_pc.value) == 0 and (int(dut.seq_io_val.value) & 1) == 1
    await step_system(dut, emu, run_en=1, pin_raw=0xFFF, soft_rst=1, side_cfg=prog.side_cfg)
    assert read_rtl_state(dut) == (0, 0xFF, 0x00, 0x0)


@cocotb.test()
async def test_seq_stage3_mov_and_fifo_stalls(dut):
    """MOV X/Y/pull/push stalls, same-clock host pop on full RX FIFO, soft_reset on stall."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    prog = assemble("""
        .side_set 1 0
        mov x, 63
        mov y, 42
        pull side 1             ; stalls while TX empty, side-set sets IO0=1
        out y, 8, msb           ; Y <= pulled byte
        in  PIN0, 8, msb        ; ISR <= 8 samples of PIN0
        push side 0             ; stalls while RX full
    done: jmp always, done
    """)
    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=0, side_cfg=prog.side_cfg)
    await load_imem_both(dut, emu, prog.words)
    emu.write_config(clk_div=0, ctrl=0, od_mask=0, side_cfg=prog.side_cfg)

    # Pre-fill RX FIFO with 8 bytes via a quick loader program? Instead run 8 quick pushes first!
    # First test pull stall -> host push -> complete
    for _ in range(4):
        await step_system(dut, emu, run_en=1, pin_raw=(1 << 8), side_cfg=prog.side_cfg)
    assert int(dut.seq_pc.value) == 2 and int(dut.seq_x.value) == 63 and int(dut.seq_y.value) == 42

    # Push TX byte while stalled -> completes on next clock (1 pull + 8 out + 8 in + 1 push = 18 clocks)
    await step_system(dut, emu, run_en=1, tx_wr=1, tx_byte=0x5B, pin_raw=(1 << 8),
                      side_cfg=prog.side_cfg)
    for _ in range(20):
        await step_system(dut, emu, run_en=1, pin_raw=(1 << 8), side_cfg=prog.side_cfg)
    assert int(dut.seq_y.value) == 0x5B
    assert await step_system(dut, emu, run_en=1, rx_rd=1, side_cfg=prog.side_cfg) == 0xFF

    # Now specifically test push stalling when RX FIFO is full, WITH host pop on SAME clock!
    fill_prog = assemble("""
        mov x, 8
    lp: in IO0, 8, msb
        push
        jmp always, lp
    """)
    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=0)
    await load_imem_both(dut, emu, fill_prog.words)
    emu.write_config(clk_div=0, ctrl=0, od_mask=0, side_cfg=0)

    # Run until RX FIFO is completely full (8 entries) and pc is stalled at pc=2 (push)
    for _ in range(100):
        await step_system(dut, emu, run_en=1, pin_raw=0x01)
        if int(dut.seq_rx_full.value) == 1 and int(dut.seq_pc.value) == 2:
            break
    assert int(dut.seq_rx_full.value) == 1 and int(dut.seq_pc.value) == 2
    saved_isr = int(dut.seq_isr.value)

    # Same-clock host RX pop while push tries to run on full RX FIFO:
    # rx_full==1 is seen on this clock -> push MUST stall (pc stays 2, isr unchanged), pop succeeds
    popped = await step_system(dut, emu, run_en=1, rx_rd=1, pin_raw=0x01)
    # First sampled byte starts while sync2 transitions 0->1 -> 0b0111_1111 = 0x7F
    assert popped == 0x7F
    assert int(dut.seq_pc.value) == 2 and int(dut.seq_isr.value) == saved_isr
    assert int(dut.seq_rx_full.value) == 0

    # Next clock sees rx_full==0 -> push completes, isr clears to 0, pc advances to 3
    await step_system(dut, emu, run_en=1, pin_raw=0x01)
    assert int(dut.seq_pc.value) == 3 and int(dut.seq_isr.value) == 0
    assert int(dut.seq_rx_full.value) == 1

    # soft_reset while stalled on pull clears FIFOs & sequencer
    pull_stall = assemble("pull\nj: jmp always, j").words
    emu = Emulator(trace=False)
    await init_and_reset_seq(dut, clk_div=0)
    await load_imem_both(dut, emu, pull_stall)
    emu.write_config(clk_div=0, ctrl=0, od_mask=0, side_cfg=0)
    await step_system(dut, emu, run_en=1)
    assert int(dut.seq_pc.value) == 0
    await step_system(dut, emu, run_en=1, soft_rst=1)
    assert read_rtl_state(dut) == (0, 0xFF, 0x00, 0x0)


@cocotb.test()
async def test_seq_stage3_full_random_model_comparison(dut):
    """20 seeds x 3000 clocks: full-ISA random programs, host FIFOs, sync inputs, soft_reset."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    base_seed = 0x51A9E300
    for s_idx in range(20):
        seed = base_seed + s_idx
        dut._log.info(f"Stage 3 random comparison seed = {seed:#x}")
        print(f"Stage 3 random comparison seed = {seed:#x}")
        rng = random.Random(seed)

        clk_div = rng.randint(0, 4)
        side_n = rng.randint(0, 3)
        side_base = rng.randint(0, 15)
        side_cfg = (side_base << 4) | side_n
        od_mask = rng.randrange(0, 256)
        jmp_pin_sel = rng.randint(0, 15)

        words = []
        for _ in range(64):
            op = rng.randint(0, 7)
            field = rng.randrange(0, 32)
            opr = rng.randrange(0, 256)
            words.append((op << 13) | (field << 8) | opr)

        emu = Emulator(trace=False)
        await init_and_reset_seq(
            dut,
            clk_div=clk_div,
            side_cfg=side_cfg,
            od_mask=od_mask,
            jmp_pin_sel=jmp_pin_sel,
        )
        await load_imem_both(dut, emu, words)
        emu.write_config(
            clk_div=clk_div, ctrl=jmp_pin_sel, od_mask=od_mask, side_cfg=side_cfg
        )

        for cyc in range(3000):
            en = 0 if rng.random() < 0.10 else 1
            pin_raw = rng.randrange(0, 1 << 12)
            tx_wr = 1 if rng.random() < 0.25 else 0
            tx_byte = rng.randrange(0, 256)
            rx_rd = 1 if rng.random() < 0.25 else 0
            soft_rst = 1 if rng.random() < 0.002 else 0

            await step_system(
                dut,
                emu,
                run_en=en,
                pin_raw=pin_raw,
                tx_wr=tx_wr,
                tx_byte=tx_byte,
                rx_rd=rx_rd,
                soft_rst=soft_rst,
                clk_div=clk_div,
                jmp_pin_sel=jmp_pin_sel,
                od_mask=od_mask,
                side_cfg=side_cfg,
            )


# --------------------------------------------------------------------- Stage 4
@cocotb.test()
async def test_seq_stage4_uart_tx(dut):
    """Run programs/uart_tx.asm on RTL vs Emulator; check every clock and bit-exact waveform."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    payload = [0xA5, 0x00, 0xFF, 0x3C]
    for clk_div, d in ((0, 3), (3, 3), (1, 7), (5, 1)):
        B = (d + 1) * (clk_div + 1)
        prog = assemble(read_prog("uart_tx.asm"), defines={"D": d})

        emu = Emulator(trace=True)
        await init_and_reset_seq(dut, clk_div=clk_div, side_cfg=prog.side_cfg)
        await load_imem_both(dut, emu, prog.words)
        emu.write_config(clk_div=clk_div, ctrl=0, od_mask=0, side_cfg=prog.side_cfg)

        for b in payload:
            await step_system(
                dut,
                emu,
                run_en=0,
                tx_wr=1,
                tx_byte=b,
                clk_div=clk_div,
                side_cfg=prog.side_cfg,
            )

        rtl_trace = []
        for _ in range(60 * B):
            await step_system(
                dut,
                emu,
                run_en=1,
                clk_div=clk_div,
                side_cfg=prog.side_cfg,
            )
            rtl_trace.append(read_composed_io(dut, od_mask=0))

        assert rtl_trace == emu.trace[len(payload):], (clk_div, d)
        assert decode_uart(rtl_trace, 0, B) == payload, (clk_div, d)
        assert bit(rtl_trace, 0, -1) == 1


@cocotb.test()
async def test_seq_stage4_spi_master(dut):
    """Run programs/spi_master.asm on RTL vs Emulator with loopback, fixed-reply slave, and duty check."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    async def run_spi_rtl(clk_div, h, slave, bytes_out, record_trace=False):
        prog = assemble(read_prog("spi_master.asm"), defines={"H": h})
        emu = Emulator(trace=False)
        await init_and_reset_seq(dut, clk_div=clk_div, side_cfg=prog.side_cfg)
        await load_imem_both(dut, emu, prog.words)
        emu.write_config(clk_div=clk_div, ctrl=0, od_mask=0, side_cfg=prog.side_cfg)

        for b in bytes_out:
            await step_system(
                dut,
                emu,
                run_en=0,
                tx_wr=1,
                tx_byte=b,
                clk_div=clk_div,
                side_cfg=prog.side_cfg,
            )

        got, results, trace = [], [], []
        for _ in range(20000):
            out, _, _ = read_composed_io(dut, od_mask=0)
            assert out == emu.io_out
            slave.update(out & 1, (out >> 1) & 1, (out >> 3) & 1)
            if slave.cs_n == 1 and slave.rising == 8:
                got.append(slave.rx)
                slave.rising = 0
            rx_rd = 1 if int(dut.seq_rx_empty.value) == 0 else 0
            popped = await step_system(
                dut,
                emu,
                run_en=1,
                pin_raw=(slave.miso << 2),
                rx_rd=rx_rd,
                clk_div=clk_div,
                side_cfg=prog.side_cfg,
            )
            if record_trace:
                trace.append(read_composed_io(dut, od_mask=0))
            if popped is not None:
                results.append(popped)
            if len(results) == len(bytes_out):
                break
        assert len(results) == len(bytes_out), (clk_div, h, len(results))
        return got, results, trace

    for clk_div, h in ((0, 1), (2, 1), (0, 3), (3, 0)):
        got, res, _ = await run_spi_rtl(
            clk_div, h, SpiSlave(loopback=True), [0x5A, 0xC3, 0x00, 0xFF]
        )
        assert got == res == [0x5A, 0xC3, 0x00, 0xFF], (clk_div, h, got, res)

        got, res, _ = await run_spi_rtl(
            clk_div, h, SpiSlave(reply=0xA7), [0x3C, 0x81]
        )
        assert got == [0x3C, 0x81] and res == [0xA7, 0xA7], (clk_div, h, got, res)

    # Verify SCK idle low and H+2=3 clocks high for clk_div=0, H=1
    got, res, t = await run_spi_rtl(0, 1, SpiSlave(loopback=True), [0x55], record_trace=True)
    assert got == res == [0x55]
    assert bit(t, 0, 3) == 0 and bit(t, 0, -1) == 0
    highs, cur, start = [], bit(t, 0, 0), 0
    for i in range(1, len(t)):
        if bit(t, 0, i) != cur:
            if cur:
                highs.append(i - start)
            cur, start = bit(t, 0, i), i
    assert set(highs[:8]) == {3}, highs[:8]


@cocotb.test()
async def test_seq_stage4_i2c_write(dut):
    """Run programs/i2c_write.asm on RTL vs Emulator for ACK and NACK with open-drain wired-AND."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    data = [0xA6, 0x3C]
    od_mask = 0b11
    for clk_div, q in ((0, 1), (2, 1), (1, 3)):
        prog = assemble(read_prog("i2c_write.asm"), defines={"Q": q})
        for ack in (True, False):
            emu = Emulator(trace=False)
            await init_and_reset_seq(
                dut, clk_div=clk_div, od_mask=od_mask, side_cfg=prog.side_cfg
            )
            await load_imem_both(dut, emu, prog.words)
            emu.write_config(
                clk_div=clk_div, ctrl=0, od_mask=od_mask, side_cfg=prog.side_cfg
            )

            for b in data:
                await step_system(
                    dut,
                    emu,
                    run_en=0,
                    tx_wr=1,
                    tx_byte=b,
                    clk_div=clk_div,
                    od_mask=od_mask,
                    side_cfg=prog.side_cfg,
                )

            sl = I2cSlave(ack=ack)
            res = []
            for _ in range(8000):
                out, oe, _ = read_composed_io(dut, od_mask=od_mask)
                assert (out, oe) == (emu.io_out, emu.io_oe)
                # Raw seq_io_oe stays 0; composed oe comes from od_mask + ~seq_io_val
                assert int(dut.seq_io_oe.value) == 0
                sda_m = (out & 1) if (oe & 1) else 1
                scl_m = ((out >> 1) & 1) if (oe & 2) else 1
                sda = sda_m & (0 if sl.pull else 1)
                sl.update(sda, scl_m)

                rx_rd = 1 if int(dut.seq_rx_empty.value) == 0 else 0
                popped = await step_system(
                    dut,
                    emu,
                    run_en=1,
                    pin_raw=(sda | (scl_m << 1)),
                    rx_rd=rx_rd,
                    clk_div=clk_div,
                    od_mask=od_mask,
                    side_cfg=prog.side_cfg,
                )
                if popped is not None:
                    res.append(popped)
                if len(res) == len(data):
                    break

            assert sl.bytes == data and sl.starts == 2 and sl.stops == 2, (
                clk_div, q, ack, sl.bytes, sl.starts, sl.stops
            )
            assert res == [0 if ack else 1] * 2, (clk_div, q, ack, res)
