#!/usr/bin/env python3
"""Two-pass assembler for the protocol emulator ISA v1.1.

Syntax (one instruction per line, ';' starts a comment, 'label:' defines a label):
    .equ NAME VALUE              constant, usable wherever a number is (A+B sums allowed)
    .side_set N BASE             N side-set pins (0..3) starting at pin BASE

    set IO0, 1 [side V] [delay]          pin value
    set oe IO0, 1 [side V] [delay]       output enable (IO0..IO7)
    nop [side V] [delay]
    out DEST, n, lsb|msb [side V] [delay]   DEST: IO0..7, POUT0..3, null, x, y
    in  SRC,  n, lsb|msb [side V] [delay]   SRC : IO0..7, PIN0..3
    wait 0|1, PIN0 [side V] [delay]
    jmp always|x--|y--|txe|pin|npin|xnz|xz, label [side V] [delay]
    mov x|y, imm [side V] [delay]
    pull | push [side V] [delay]            (also: mov pull / mov push)

`side V` is only legal when .side_set N > 0.  V is N bits wide.  When omitted the
side-set pins keep their value.  The delay budget shrinks to 4-N bits when
side-set is on (31 max with N=0).
Pin names: IO0..IO7 -> ids 0..7; POUT0..3 and PIN0..3 -> ids 8..11.
"""
import argparse
import json
import re
import sys

IMEM_DEPTH = 64


class AsmError(Exception):
    pass


class Program:
    def __init__(self, words, side_n, side_base, listing):
        self.words, self.side_n, self.side_base, self.listing = words, side_n, side_base, listing

    @property
    def side_cfg(self):
        return (self.side_base << 4) | self.side_n


def _pin(tok, role):
    t = tok.upper()
    m = re.fullmatch(r"(IO|POUT|PIN)(\d+)", t)
    if not m:
        raise AsmError(f"bad pin name '{tok}'")
    kind, i = m.group(1), int(m.group(2))
    if kind == "IO" and i < 8:
        return i
    if kind in ("POUT", "PIN") and i < 4:
        if role == "w" and kind == "PIN":
            raise AsmError(f"{tok} is input-only")
        if role == "r" and kind == "POUT":
            raise AsmError(f"{tok} is output-only")
        return 8 + i
    raise AsmError(f"pin '{tok}' out of range")


def assemble(text, defines=None):
    equs = dict(defines or {})
    side_n, side_base = 0, 0
    items = []          # (lineno, src, label_list_before, tokens)
    labels = {}
    pending = []

    # ---------------- pass 1: strip, directives, labels
    for ln, raw in enumerate(text.splitlines(), 1):
        line = raw.split(";")[0].strip()
        while True:
            m = re.match(r"^([A-Za-z_]\w*):\s*(.*)$", line)
            if not m:
                break
            name = m.group(1)
            if name in labels or name in pending:
                raise AsmError(f"line {ln}: duplicate label '{name}'")
            pending.append(name)
            line = m.group(2)
        if not line:
            continue
        toks = line.replace(",", " ").split()
        if toks[0].lower() == ".equ":
            if len(toks) != 3:
                raise AsmError(f"line {ln}: .equ NAME VALUE")
            equs.setdefault(toks[1], int(toks[2], 0))   # caller defines override file
            continue
        if toks[0].lower() == ".side_set":
            if len(toks) != 3:
                raise AsmError(f"line {ln}: .side_set N BASE")
            side_n, side_base = int(toks[1], 0), int(toks[2], 0)
            if not 0 <= side_n <= 3 or not 0 <= side_base <= 11:
                raise AsmError(f"line {ln}: .side_set range (N 0..3, BASE 0..11)")
            if side_n > 0 and side_base + side_n > 12:
                raise AsmError(f"line {ln}: .side_set BASE + N must be <= 12")
            continue
        for p in pending:
            labels[p] = len(items)
        pending = []
        items.append((ln, raw.rstrip(), toks))
    for p in pending:
        labels[p] = len(items)
    if len(items) > IMEM_DEPTH:
        raise AsmError(f"program has {len(items)} instructions, IMEM holds {IMEM_DEPTH}")

    def num(tok, ln, lo, hi, what):
        def atom(t):
            if t in equs:
                return equs[t]
            try:
                return int(t, 0)
            except ValueError:
                raise AsmError(f"line {ln}: bad number '{tok}' for {what}")
        v = sum(atom(t) for t in tok.split("+"))      # NAME, number or A+B
        if not lo <= v <= hi:
            raise AsmError(f"line {ln}: {what} {v} out of range {lo}..{hi}")
        return v

    # ---------------- pass 2: encode
    words, listing = [], []
    for addr, (ln, src, toks) in enumerate(items):
        try:
            toks = list(toks)
            mn = toks.pop(0).lower()
            # pull trailing 'side V' and delay
            side = None
            dly = 0
            if "side" in [t.lower() for t in toks]:
                k = [t.lower() for t in toks].index("side")
                if k + 1 >= len(toks):
                    raise AsmError("'side' needs a value")
                if side_n == 0:
                    raise AsmError("'side' used but .side_set N is 0")
                side = num(toks[k + 1], ln, 0, (1 << side_n) - 1, "side value")
                del toks[k:k + 2]
            max_dly = 31 if side_n == 0 else (1 << (4 - side_n)) - 1
            def take_delay(args, nfixed):
                if len(args) == nfixed:
                    return 0
                if len(args) == nfixed + 1:
                    return num(args[nfixed], ln, 0, max_dly, "delay")
                raise AsmError("too many operands")

            if mn == "nop":
                dly = take_delay(toks, 0)
                op, opr = 0, 0x0F                 # set pin15 (no-op)
            elif mn == "set":
                oe = bool(toks) and toks[0].lower() == "oe"
                if oe:
                    toks.pop(0)
                if len(toks) < 2:
                    raise AsmError("set [oe] PIN, 0|1")
                pid = _pin(toks[0], "w")
                if oe and pid >= 8:
                    raise AsmError("oe is only available on IO0..IO7")
                val = num(toks[1], ln, 0, 1, "value")
                dly = take_delay(toks, 2)
                op, opr = 0, (int(oe) << 7) | (val << 6) | pid
            elif mn in ("out", "in"):
                if len(toks) < 3:
                    raise AsmError(f"{mn} PIN, n, lsb|msb")
                if mn == "out" and toks[0].lower() in ("null", "x", "y"):
                    pid = {"null": 12, "x": 13, "y": 14}[toks[0].lower()]
                else:
                    pid = _pin(toks[0], "w" if mn == "out" else "r")
                n = num(toks[1], ln, 1, 8, "bit count")
                d = toks[2].lower()
                if d not in ("lsb", "msb"):
                    raise AsmError("direction must be lsb or msb")
                dly = take_delay(toks, 3)
                op, opr = (1 if mn == "out" else 2), (pid << 4) | ((d == "msb") << 3) | (n - 1)
            elif mn == "wait":
                if len(toks) < 2:
                    raise AsmError("wait 0|1, PIN")
                lvl = num(toks[0], ln, 0, 1, "level")
                pid = _pin(toks[1], "r")
                dly = take_delay(toks, 2)
                op, opr = 3, (lvl << 7) | pid
            elif mn == "jmp":
                if len(toks) < 2:
                    raise AsmError("jmp COND, label")
                cond = toks[0].lower()
                tgt = toks[1]
                if tgt not in labels:
                    raise AsmError(f"unknown label '{tgt}'")
                dly = take_delay(toks, 2)
                a = {"always": 0, "x--": 1, "y--": 2, "txe": 3}
                b = {"pin": 0, "npin": 1, "xnz": 2, "xz": 3}
                if cond in a:
                    op, opr = 4, (a[cond] << 6) | labels[tgt]
                elif cond in b:
                    op, opr = 6, (b[cond] << 6) | labels[tgt]
                else:
                    raise AsmError(f"unknown jmp condition '{cond}'")
            elif mn in ("mov", "pull", "push"):
                if mn == "mov" and toks and toks[0].lower() in ("pull", "push"):
                    mn = toks.pop(0).lower()
                if mn in ("pull", "push"):
                    dly = take_delay(toks, 0)
                    op, opr = 5, ((2 if mn == "pull" else 3) << 6)
                else:
                    if len(toks) < 2 or toks[0].lower() not in ("x", "y"):
                        raise AsmError("mov x|y, imm")
                    imm = num(toks[1], ln, 0, 63, "immediate")
                    dly = take_delay(toks, 2)
                    op, opr = 5, ((0 if toks[0].lower() == "x" else 1) << 6) | imm
            else:
                raise AsmError(f"unknown mnemonic '{mn}'")

            if side_n == 0:
                field = dly
            else:
                field = (((1 if side is not None else 0) << 4)
                         | ((side or 0) << (4 - side_n)) | dly)
            w = (op << 13) | (field << 8) | opr
        except AsmError as e:
            raise AsmError(f"line {ln}: {e}" if not str(e).startswith("line") else str(e))
        words.append(w)
        listing.append(f"{addr:02d}: {w:04x}   {src.strip()}")
    return Program(words, side_n, side_base, listing)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source")
    ap.add_argument("-o", "--output", help="output .hex (default: source with .hex)")
    ap.add_argument("-l", "--listing", action="store_true")
    ap.add_argument("-D", "--define", action="append", default=[], metavar="NAME=VALUE")
    a = ap.parse_args()
    defs = {k: int(v, 0) for k, v in (d.split("=") for d in a.define)}
    try:
        prog = assemble(open(a.source).read(), defs)
    except AsmError as e:
        sys.exit(f"error: {e}")
    out = a.output or re.sub(r"\.\w+$", "", a.source) + ".hex"
    with open(out, "w") as f:
        f.write("\n".join(f"{w:04x}" for w in prog.words) + "\n")
    with open(re.sub(r"\.hex$", "", out) + ".cfg.json", "w") as f:
        json.dump({"side_n": prog.side_n, "side_base": prog.side_base,
                   "side_cfg": prog.side_cfg, "words": len(prog.words)}, f)
    if a.listing:
        print("\n".join(prog.listing))
    print(f"{len(prog.words)} words -> {out}")


if __name__ == "__main__":
    main()
