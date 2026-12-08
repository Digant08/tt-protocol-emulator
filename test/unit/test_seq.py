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
    dut.seq_tx_data.value = 0
    dut.seq_tx_empty.value = 1
    dut.seq_rx_full.value = 0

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


def assert_matches_model(dut, emu, ctx="", full_dbg=False):
    rtl = read_rtl_state(dut)
    mod = (emu.pc, emu.pin_val, emu.oe, emu.pout)
    assert rtl == mod, f"{ctx}: RTL(pc,io_val,io_oe,pout)={rtl} != model={mod}"
    # Also verify open-drain composed io_out/io_oe match Emulator properties
    od = int(dut.seq_od_mask.value)
    rtl_io_out = rtl[1] & (~od & 0xFF)
    rtl_io_oe = ((rtl[2] & (~od & 0xFF)) | ((~rtl[1] & 0xFF) & od)) & 0xFF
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
