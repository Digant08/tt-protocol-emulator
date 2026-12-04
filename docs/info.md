<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

Programmable Protocol Emulator (`tt_um_digant08_protocol_emulator`) is a reprogrammable hardware engine designed to emulate common serial communication protocols such as UART, SPI, and I2C using Tiny Tapeout's dedicated inputs (`ui_in`), dedicated outputs (`uo_out`), and bidirectional IOs (`uio_in`/`uio_out`/`uio_oe`).

This baseline commit configures the project top module and documentation structure; the initial RTL stub drives `uo_out = ui_in + uio_in` while the programmable protocol state machine and configuration registers are implemented.

## How to test

Run the local cocotb testbench from the `test/` directory with `iverilog` and `cocotb` installed:

```sh
cd test
make
```

The testbench resets the design, drives `ui_in` and `uio_in`, and verifies the expected `uo_out` response while dumping waveforms to `test/tb.fst`.

## External hardware

None required for simulation. For hardware testing on a Tiny Tapeout demo board, standard serial adapters (USB-UART bridge, SPI controller/peripheral, or I2C pull-up resistors and target device) can be connected via the PMOD headers.
