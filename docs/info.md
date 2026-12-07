<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

Programmable Protocol Emulator (`tt_um_digant08_protocol_emulator`) is a reprogrammable hardware engine targeting the Tiny Tapeout IHP 130nm CMOS5L shuttle (`8x4` tiles) for the Jane Street × Tiny Tapeout Protocol Emulator ASIC competition. Rather than hardcoding fixed peripherals, it is designed to load protocol programs over a host SPI control interface (`HOST_SCK`, `HOST_MOSI`, `HOST_CS_N`, `HOST_MISO`) and execute cycle-accurate bit-level pin transitions across dedicated (`PROTO_IN[3:0]`, `PROTO_OUT[3:0]`) and bidirectional (`PROTO_IO[7:0]`) protocol pins to emulate serial protocols such as UART, SPI, and I2C, gated by `RUN_EN` with status outputs (`TX_FULL`, `RX_VALID`, `BUSY`).

This initial baseline commit configures the repository metadata, pinout mapping, and template RTL stub (`uo_out = ui_in + uio_in`) while the programmable execution engine and instruction memory are under active development.

## How to test

Run the local cocotb RTL simulation from the `test/` directory with `iverilog` and `cocotb` installed:

```sh
cd test
make
```

The testbench (`test/tb.v` + `test/test.py`) resets the design via `rst_n`, drives `ui_in` and `uio_in`, verifies the baseline `uo_out` response, and writes waveforms to `test/tb.fst`.

## External hardware

None required for RTL simulation. On a Tiny Tapeout demo board, an external host controller (such as the RP2350 over SPI) can load programs and control `RUN_EN`, while external Pmod transceivers or I2C pull-up resistors can connect to the `PROTO_IN`, `PROTO_OUT`, and `PROTO_IO` pins.
