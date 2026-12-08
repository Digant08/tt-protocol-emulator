# Protocol emulator: golden model, assembler, tests

    python3 tools/asm.py programs/uart_tx.asm -l     # assemble (-D NAME=VAL overrides .equ)
    python3 tests_py/test_golden.py                  # or: pytest tests_py

Spec: docs/isa_v1_1.md. Model: model/emulator.py (step() = one clock).
