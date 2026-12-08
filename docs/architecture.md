# Hardware Architecture & ISA Specification

> **Note:** [docs/isa_v1_1.md](isa_v1_1.md) supersedes the v1.0 ISA specification below and is the authoritative spec for the instruction format, IMEM depth (`64 x 16-bit`), side-set, open-drain mask, SPI config/status words, and cycle semantics. The v1.0 text below is retained for historical reference.

- **Top Module:** `tt_um_digant08_protocol_emulator`
- **Target Process / Area:** IHP 130nm CMOS5L (`ihp-sg13cmos5l`), `8x4` tiles (~1.0 mm²)
- **Clock & Reset:** Up to 60 MHz (`clk`), synchronous active-low reset (`rst_n`). All registers, FIFOs, `PC`, `uio_oe`, and outputs reset to `0` when `rst_n == 0`. Because Tiny Tapeout designs lose power/state when deselected, firmware must be reloaded over SPI after reset.

---

## 1. Pin Map & Assembler Pin IDs

Matches [info.yaml](../info.yaml).

### Host Control & Status (`ui_in[3:0]`, `uo_out[3:0]`)

| Chip Pin | Direction | `info.yaml` Name | Function |
| :--- | :--- | :--- | :--- |
| `ui_in[0]` | Input | `HOST_SCK` | Host SPI clock |
| `ui_in[1]` | Input | `HOST_MOSI` | Host SPI master-out, chip-in |
| `ui_in[2]` | Input | `HOST_CS_N` | Host SPI chip select (active low) |
| `ui_in[3]` | Input | `RUN_EN` | Execution enable (`1`=run, `0`=pause) |
| `uo_out[0]` | Output | `HOST_MISO` | Host SPI master-in, chip-out |
| `uo_out[1]` | Output | `TX_FULL` | `1` when TX FIFO (8 bytes) is full |
| `uo_out[2]` | Output | `RX_VALID` | `1` when RX FIFO is non-empty |
| `uo_out[3]` | Output | `BUSY` | `1` when engine is actively executing / not idle |

### Protocol Pins (`uio[7:0]`, `uo_out[7:4]`, `ui_in[7:4]`)

| Pin ID (`[3:0]`) | Chip Pin(s) | `info.yaml` Name | Assembler Name | Valid Instructions |
| :--- | :--- | :--- | :--- | :--- |
| `0..7` | `uio[0..7]` (`uio_in`, `uio_out`, `uio_oe`) | `PROTO_IO0..7` | `IO0..IO7` | `SET`, `OUT`, `IN`, `WAIT` (and `JMP` via `jmp_pin_sel`) |
| `8..11` | `uo_out[7:4]` | `PROTO_OUT0..3` | `POUT0..POUT3` | `SET` (value only), `OUT` |
| `8..11` | `ui_in[7:4]` | `PROTO_IN0..3` | `PIN0..PIN3` | `IN`, `WAIT` (and `JMP` via `jmp_pin_sel`) |

*Note: Pin IDs `8..11` share numeric encodings between `POUT0..3` (output-only) and `PIN0..3` (input-only); direction is unambiguous from the opcode (`SET`/`OUT` target `POUT0..3`, while `IN`/`WAIT`/`jmp_pin_sel` read `PIN0..3`). Pin IDs `12..15` are reserved.*

---

## 2. Host SPI Command Frame

Transfers occur MSB-first while `HOST_CS_N == 0`, starting with an 8-bit command header on `HOST_MOSI`:

| Header | Command | Payload (`HOST_MOSI` → Chip) | Response (`HOST_MISO` ← Chip) | Behavior |
| :--- | :--- | :--- | :--- | :--- |
| `0x01` | Write IMEM | `[7:0]` `addr` (`0..31`), then `[15:0]` `instr` (MSB first) | `0x00` | Writes 16-bit instruction to `IMEM[addr[4:0]]` |
| `0x02` | Push TX FIFO | `[7:0]` `data` | `0x00` | Pushes 1 byte into TX FIFO (ignored if `TX_FULL`) |
| `0x03` | Pop RX FIFO | `0x00` dummy byte | `[7:0]` `data` | Returns and pops front byte of RX FIFO (`0x00` if empty) |
| `0x04` | Write Config | `[15:0]` `CLK_DIV` (MSB first), `[7:0]` `ctrl` | `0x00` | Sets 16-bit prescaler; `ctrl[3:0]` = `jmp_pin_sel` (`0..11`), `ctrl[7]` = `soft_reset` (resets `PC`, FIFOs, `X`, `Y`, shift regs; preserves `IMEM`) |
| `0x05` | Read Status | `0x00`, `0x00` dummy bytes | `[15:0]` status word (MSB first) | Byte 0: `{3'b000, PC[4:0]}`; Byte 1: `{3'b000, BUSY, RX_FULL, RX_VALID, TX_EMPTY, TX_FULL}` |

---

## 3. Internal Storage & Datapath

* **Instruction Memory (IMEM):** `32 x 16-bit` flip-flop array addressed by 5-bit `PC` (`0..31`).
* **FIFOs & Shift Registers:**
  * **TX FIFO:** `8 x 8-bit` synchronous FIFO (host write via `0x02`, engine pull via `MOV`).
  * **RX FIFO:** `8 x 8-bit` synchronous FIFO (engine push via `MOV`, host read via `0x03`).
  * **OSR (Output Shift Register):** 8-bit register fed by `TX_FIFO` pull, shifted out by `OUT`.
  * **ISR (Input Shift Register):** 8-bit register filled by `IN`, pushed to `RX_FIFO` by `MOV`.
* **Scratch Counters & Prescaler:**
  * Two 8-bit loop counters (`X`, `Y`), initialized to `0` on reset.
  * 16-bit clock divider (`CLK_DIV`), generating engine tick pulses every `CLK_DIV + 1` system clock cycles (`CLK_DIV = 0` runs at full `clk` rate).
* **Input Synchronization:**
  * All 12 readable protocol pins (`IO0..7` via `uio_in[7:0]` and `PIN0..3` via `ui_in[7:4]`) pass through 2-flip-flop synchronizers clocked by `clk` before being read by `IN`, `WAIT`, or the 12-to-1 `jmp_pin_sel` mux.

---

## 4. 16-Bit Instruction Encoding

> **Authoritative ISA Spec:** See [docs/isa_v1_1.md](isa_v1_1.md) for ISA v1.1 (the v1.0 encoding below is kept for reference only).

Every instruction is 16 bits wide. Execution runs at the divided tick rate, and `[12:8]` specifies a post-instruction delay of `0..31` engine ticks before advancing `PC`.

```
 15  13 | 12   8 | 7                   0
+-------+--------+----------------------+
|  OP   | DELAY  |      OPERANDS        |
+-------+--------+----------------------+
```

| `OP[15:13]` | Mnemonic | `[7:0]` Operand Layout | Semantics |
| :--- | :--- | :--- | :--- |
| `000` | `SET` | `[7]` `tgt` (`0`=value, `1`=`uio_oe`), `[6]` `val`, `[5:4]` `00`, `[3:0]` `pin_id` (`0..11`) | Drives pin output value (`0`/`1`) or `uio_oe` direction (`0`=in, `1`=out; `uio_oe` only affects `pin_id` `0..7`). Applies `[12:8]` delay. |
| `001` | `OUT` | `[7:4]` `pin_id` (`0..11`), `[3:0]` `bit_cnt` (`1..8`) | Shifts `bit_cnt` bits from `OSR` onto `pin_id` (1 bit per tick), then applies `[12:8]` delay. |
| `010` | `IN` | `[7:4]` `pin_id` (`0..11`), `[3:0]` `bit_cnt` (`1..8`) | Samples synchronized `pin_id` for `bit_cnt` ticks into `ISR`, then applies `[12:8]` delay. |
| `011` | `WAIT` | `[7]` `level` (`0`/`1`), `[6:4]` `000`, `[3:0]` `pin_id` (`0..11`) | Stalls until synchronized `pin_id == level`, then applies `[12:8]` delay before advancing `PC`. |
| `100` | `JMP` | `[7:5]` `cond`, `[4:0]` `target_pc` (`0..31`) | Evaluates `cond`: `000`=always, `001`=`X-- != 0` (post-decrement `X`; branches if pre-decrement `X != 0`), `010`=`Y-- != 0`, `011`=`jmp_pin == 1`, `100`=`TX_EMPTY`, `101`=`jmp_pin == 0`. Sets `PC = target_pc` if taken, else `PC + 1`, after `[12:8]` delay. |
| `101` | `MOV` | `[7:6]` `sub_op`, `[5:0]` `imm6` (`0..63`) | `00`: `X <= {2'b00, imm6}`; `01`: `Y <= {2'b00, imm6}`; `10`: Pull `TX_FIFO` → `OSR` (stalls if `TX_EMPTY`); `11`: Push `ISR` → `RX_FIFO` (stalls if `RX_FULL`). Applies `[12:8]` delay. |
| `110..111` | *Reserved* | — | Treated as `NOP` (plus `[12:8]` delay). |
