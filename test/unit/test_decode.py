# SPDX-FileCopyrightText: © 2026 Digant Panara
# SPDX-License-Identifier: Apache-2.0

import os
import random
import sys

import cocotb
from cocotb.triggers import Timer

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.asm import assemble  # noqa: E402


def ref_decode(word, side_cfg):
    """Reference decoder derived directly from model/emulator.py (_tick)."""
    op = (word >> 13) & 0x7
    field = (word >> 8) & 0x1F
    opr = word & 0xFF
    n_side = side_cfg & 0x3
    side_base = (side_cfg >> 4) & 0xF
    if n_side:
        side_en = (field >> 4) & 1
        side_val = (field >> (4 - n_side)) & ((1 << n_side) - 1)
        dly = field & ((1 << (4 - n_side)) - 1)
    else:
        side_en, side_val, dly = 0, 0, field
    return op, opr, dly, side_en, side_val, side_base, n_side


async def drive_and_check(dut, word, side_cfg):
    dut.dec_instr.value = word
    dut.dec_side_cfg.value = side_cfg
    await Timer(1, unit="ps")

    sigs = (
        dut.dec_opcode.value,
        dut.dec_operand.value,
        dut.dec_delay.value,
        dut.dec_side_en.value,
        dut.dec_side_val.value,
        dut.dec_side_base.value,
        dut.dec_side_n.value,
    )
    for s in sigs:
        assert s.is_resolvable, f"X/Z output for instr={word:#06x} side_cfg={side_cfg:#04x}"

    got = tuple(int(s) for s in sigs)
    exp = ref_decode(word, side_cfg)
    assert got == exp, f"instr={word:#06x} side_cfg={side_cfg:#04x}: got={got}, exp={exp}"


@cocotb.test()
async def test_decode_exhaustive_and_random(dut):
    """Exhaustive 65536x4 (instr, N) check plus 20000 random (instr, side_cfg) pairs."""
    # Vary side_cfg[7:4] (base) and side_cfg[3:2] (reserved) across the 4 N values.
    bases_and_rsvd = [0x00, 0x4C, 0x94, 0xF8]  # upper nibble + reserved bits [3:2]
    for n_side in range(4):
        side_cfg = bases_and_rsvd[n_side] | n_side
        for word in range(65536):
            await drive_and_check(dut, word, side_cfg)

    seed = 0xDEC0DE01
    dut._log.info(f"test_decode_exhaustive_and_random seed = {seed:#x}")
    rng = random.Random(seed)
    for _ in range(20000):
        word = rng.randrange(0, 0x10000)
        side_cfg = rng.randrange(0, 0x100)
        await drive_and_check(dut, word, side_cfg)


@cocotb.test()
async def test_decode_spot_checks(dut):
    """Hand-computed spot checks: 2 instructions for each side_n in 0..3."""
    vectors = [
        # (word, side_cfg, (op, opr, delay, side_en, side_val, side_base, side_n))
        # N = 0: field[4:0] = delay
        ((0b001 << 13) | (31 << 8) | 0xA5, 0x50, (1, 0xA5, 31, 0, 0, 5, 0)),
        ((0b100 << 13) | (19 << 8) | 0x3F, 0xB0, (4, 0x3F, 19, 0, 0, 11, 0)),
        # N = 1: {en[4], val[3], delay[2:0]}
        ((0b000 << 13) | (0b1_1_101 << 8) | 0x43, 0x41, (0, 0x43, 5, 1, 1, 4, 1)),
        ((0b011 << 13) | (0b0_1_011 << 8) | 0x82, 0x2D, (3, 0x82, 3, 0, 1, 2, 1)),
        # N = 2: {en[4], val[3:2], delay[1:0]}
        ((0b101 << 13) | (0b1_10_11 << 8) | 0x1F, 0x72, (5, 0x1F, 3, 1, 2, 7, 2)),
        ((0b110 << 13) | (0b0_11_01 << 8) | 0x84, 0x86, (6, 0x84, 1, 0, 3, 8, 2)),
        # N = 3: {en[4], val[3:1], delay[0]}
        ((0b010 << 13) | (0b1_101_1 << 8) | 0x07, 0x33, (2, 0x07, 1, 1, 5, 3, 3)),
        ((0b111 << 13) | (0b0_110_0 << 8) | 0x00, 0x9F, (7, 0x00, 0, 0, 6, 9, 3)),
    ]
    for word, side_cfg, expected in vectors:
        dut.dec_instr.value = word
        dut.dec_side_cfg.value = side_cfg
        await Timer(1, unit="ps")
        got = (
            int(dut.dec_opcode.value),
            int(dut.dec_operand.value),
            int(dut.dec_delay.value),
            int(dut.dec_side_en.value),
            int(dut.dec_side_val.value),
            int(dut.dec_side_base.value),
            int(dut.dec_side_n.value),
        )
        assert got == expected, f"word={word:#06x} cfg={side_cfg:#04x}: got={got}, exp={expected}"


@cocotb.test()
async def test_decode_against_assembler(dut):
    """Assemble '.side_set 2 4' program via tools/asm.py and verify RTL decode matches source."""
    src = """
        .side_set 2 4
    top:
        set IO0, 1 side 3 2
        out IO1, 4, msb side 1 0
        nop 3
        in  PIN0, 2, lsb side 2 1
        jmp always, top side 0 0
    """
    prog = assemble(src)
    assert prog.side_cfg == 0x42
    # Expected (side_en, side_val, delay) per instruction line:
    expected = [
        (1, 3, 2),
        (1, 1, 0),
        (0, 0, 3),
        (1, 2, 1),
        (1, 0, 0),
    ]
    for word, (exp_en, exp_val, exp_dly) in zip(prog.words, expected):
        dut.dec_instr.value = word
        dut.dec_side_cfg.value = prog.side_cfg
        await Timer(1, unit="ps")
        assert int(dut.dec_side_n.value) == 2
        assert int(dut.dec_side_base.value) == 4
        assert int(dut.dec_side_en.value) == exp_en
        assert int(dut.dec_side_val.value) == exp_val
        assert int(dut.dec_delay.value) == exp_dly
