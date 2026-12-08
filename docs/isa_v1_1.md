# Protocol Emulator ISA v1.1

Supersedes the instruction format in `docs/architecture.md` (v1.0). The golden model
(`model/emulator.py`) is the executable reference: where this text and the model
disagree, fix one of them before writing RTL.

## 1. What changed from v1.0 and why

| Change | Why |
|---|---|
| IMEM 32 -> **64** words (PC 6 bits) | An I2C master alone is 18 words; multi-protocol or command-driven programs need headroom. Cost: +512 flops (about 3% of the 8x4 area); consider an IHP SRAM macro after the first synthesis run. |
| `JMP` split into two opcodes (`100` JMPA, `110` JMPB), 6-bit target | Fits the larger PC. Also frees room for more conditions. |
| `OUT`/`IN` gain a **direction bit** | UART is LSB-first, SPI/I2C are MSB-first. |
| **Side-set** (config `side_cfg`, optional per instruction) | Lets one instruction move data *and* change a clock pin on the same tick. Needed for clean SPI/I2C timing; no extra instruction slots. |
| `OUT` destinations **NULL / X / Y** (pin ids 12/13/14) | Data-dependent branching (`out x,1` then `jmp xnz`), the basis for bit-stuffing and CRC-style programs. |
| New JMP conditions `X != 0`, `X == 0` (no decrement) | Branch on data without consuming the counter. |
| **Open-drain mask** `od_mask` in config | One `OUT` or `SET` drives I2C lines correctly (value 1 releases the line). |
| Defined stall, reset, timing and RUN_EN semantics | v1.0 left these open. |

Moved: the `jmp_pin == 1/0` conditions now live in JMPB; `TX_EMPTY` stays in JMPA (cond 3). v1.0's `JMP` cond `101` is replaced by JMPB `01`.

## 2. Instruction word (16 bits)

```
[15:13] opcode | [12:8] field | [7:0] operand
```

`field` (5 bits) is split by config `side_cfg[1:0]` = N (side-set width, 0..3):

* N = 0: `field` = delay (0..31 ticks).
* N > 0: `field` = `{side_en, side_value[N-1:0], delay[3-N:0]}`; delay is 4-N bits (e.g. N=3 leaves a 1-bit delay, 0..1).
  If `side_en`=1, pins `side_base .. side_base+N-1` take `side_value` (bit i -> pin base+i).
  `BASE + N` must be <= 12 so all side-set pins stay within pin ids `0..11`.
  Pin ids 12..15 have no pin; writes to them (including via side-set) are ignored.

| Opcode | Name | Operand `[7:0]` |
|---|---|---|
| `000` | SET | `[7]` target (0 = pin value, 1 = output enable), `[6]` value, `[3:0]` pin id |
| `001` | OUT | `[7:4]` dest, `[3]` dir (0 LSB-first, 1 MSB-first), `[2:0]` bit count - 1 |
| `010` | IN | `[7:4]` pin id, `[3]` dir, `[2:0]` bit count - 1 |
| `011` | WAIT | `[7]` level, `[3:0]` pin id |
| `100` | JMPA | `[7:6]` cond: `00` always, `01` X-- != 0, `10` Y-- != 0, `11` TX FIFO empty; `[5:0]` target |
| `101` | MOV | `[7:6]` sub-op: `00` X <- imm, `01` Y <- imm, `10` pull TX FIFO -> OSR, `11` push ISR -> RX FIFO (ISR cleared); `[5:0]` imm |
| `110` | JMPB | `[7:6]` cond: `00` jmp_pin == 1, `01` jmp_pin == 0, `10` X != 0, `11` X == 0; `[5:0]` target |
| `111` | reserved | executes as NOP |

Pin ids: `0..7` = IO0..IO7, `8..11` = POUT0..3 (writes) / PIN0..3 (reads), `12..15` no pin.
`OUT` dest `12` and `15` = NULL (discard), `13` = X, `14` = Y. `SET` on ids 12..15 is a no-op
(`nop` assembles to `set pin15`). Two NOP encodings exist (`0x000F` from the assembler's `nop` pseudo-op, `0xE000` opcode `111` used to fill unused IMEM); both are 1-tick no-ops. Pin ids 12..15 always read as 0; this applies to IN, WAIT and jmp_pin_sel. (The assembler forbids pin12..15 on wait.) `SET oe` on ids 8..11 is a no-op.

## 3. Host SPI commands (`HOST_CS_N`=0, mode 0)

| Cmd | Function |
|---|---|
| `0x01` | Write IMEM: `addr[5:0]` + 16-bit word. Accepted only while `RUN_EN`=0. |
| `0x02` | Push byte to TX FIFO (dropped if full). |
| `0x03` | Pop byte from RX FIFO, shifted out on MISO. |
| `0x04` | Config: `CLK_DIV[15:0]`, `ctrl[7:0]`, `od_mask[7:0]`, `side_cfg[7:0]` |
| `0x05` | Status: BUSY, RX_FULL, RX_VALID, TX_FULL, TX_EMPTY, PC[5:0] |

`ctrl[3:0]` = jmp_pin_sel (pin id 0..11 read by JMPB pin conditions), `ctrl[7]` = self-clearing
soft_reset. `side_cfg[1:0]` = side-set width N, `side_cfg[7:4]` = base pin id; `side_cfg[3:2]` are reserved and ignored.

## 4. Cycle semantics

* **Tick**: one every `CLK_DIV+1` clocks (`CLK_DIV=0`: every clock). Prescaler holds while `RUN_EN`=0.
* **Timing**: an instruction takes `1 + delay` ticks. It executes on its first tick; its effect
  is visible on the pins right after that clock edge (outputs are registered).
* **Multi-bit OUT/IN**: one bit per `1 + delay` ticks, so `n * (1 + delay)` in total. IN samples at the
  start of each bit slot. OUT to X/Y first clears the register, then shifts bits in like the ISR (MSB-first: `X=(X<<1)|bit`; LSB-first: `X=(X>>1)|(bit<<7)`). Because bits shift in like the ISR, for a 1-bit OUT, MSB-first gives `X = 0` or `1` and LSB-first gives `X = 0` or `0x80`.
* **Stalls**: WAIT (level not met), `pull` (TX empty), `push` (RX full) re-evaluate every tick. The delay
  starts only after the instruction completes. Side-set is applied on every evaluation, including stall ticks.
* **Side-set** is applied after the main effect and wins on a pin conflict. It does not change output enables.
* **JMP X-- / Y--**: test non-zero, then decrement (wraps 0 -> 255 even when not taken). Reserved conditions never occur.
* **Shifting**: `OUT` LSB-first outputs OSR[0] and shifts right; MSB-first outputs OSR[7] and shifts left.
  `IN` LSB-first shifts into ISR[7], right; MSB-first shifts into ISR[0], left. IN shifts into the existing ISR without clearing it first; only push (or reset) clears the ISR. Programs doing several short INs should push when done.
* **Inputs**: 2-FF synchronizers on all 12 readable pins; reads see 2 clocks of latency.
* **Open drain** (`od_mask` bit set, IO0..7 only): `io_out` forced 0, `io_oe = ~pin_value`; `SET oe` is ignored.
* **Reset / soft_reset**: PC, X, Y, OSR, ISR = 0; FIFOs empty; `uio_oe` = 0; IO0..7 values = 1; POUT = 0;
  delay and bit counters cleared. IMEM is **not** reset (host reloads after power-up); synchronizers are
  reset by `rst_n` only. soft_reset keeps IMEM, config and synchronizers.
* **RUN_EN = 0**: sequencer and prescaler pause; outputs hold. BUSY mirrors RUN_EN for now.
* **IMEM wrap**: PC wraps from 63 to 0.

## 5. Assembler summary (`tools/asm.py`)

```
.equ NAME VALUE          .side_set N BASE
set [oe] PIN, v [side V] [d]     nop [side V] [d]
out DEST, n, lsb|msb [side V] [d]    in SRC, n, lsb|msb [side V] [d]
wait 0|1, PIN [side V] [d]
jmp always|x--|y--|txe|pin|npin|xnz|xz, label [side V] [d]
mov x|y, imm [side V] [d]  |  pull [side V] [d]  |  push [side V] [d]
```
The assembler writes `prog.hex` and `prog.cfg.json` (`side_cfg` to load with SPI cmd `0x04`).

## 6. Example programs and measured size

| Program | Words | Verified in golden model |
|---|---|---|
| `uart_tx.asm` | 7 | exact waveform, 4 (CLK_DIV, delay) pairs, back-to-back bytes |
| `spi_master.asm` | 15 | mode 0, loopback and fixed-reply slave, 4 timing pairs |
| `i2c_write.asm` | 18 | START/byte/ACK/STOP, ACK and NACK, 3 timing pairs, open-drain wired-AND |

## 7. Known open items

1. Cycle-level agreement with RTL is untested (no RTL yet); the model fixes the convention first.
2. `BUSY` is just `RUN_EN`; refine when the host driver needs a real idle indicator.
3. Low-speed USB and 10BASE-T are not attempted; `OUT x`/`jmp xnz` gives data branching, but no ALU
   (no XOR/ADD) means CRC will cost many instructions. Revisit after baseline protocols work in RTL.
4. IMEM as flops vs SRAM macro: decide from synthesis area.
5. Host SPI wire format: resolved — see Section 8 ("Host interface (SPI wire format)").

## 8. Host interface (SPI wire format)

### General rules

* SPI mode 0, MSB first. Chip samples `HOST_MOSI` on `HOST_SCK` rising edge and changes `HOST_MISO` on falling edge.
* One `HOST_CS_N`-low period = one command; the first byte is the command byte. `HOST_CS_N` going high ends the transaction and resets the command parser.
* A command takes effect only after **all** its bytes have arrived. If `HOST_CS_N` rises early, the command is cancelled and nothing changes.
* Unknown command bytes (not `0x01..0x05`) are ignored; `HOST_MISO` stays `0` until `HOST_CS_N` rises. Bytes beyond a command's length are ignored.
* `HOST_MISO` is `0` whenever it is not carrying data (plain push-pull output, no tri-state).
* **Design target:** `HOST_SCK <= clk/8` (7.5 MHz at 60 MHz), because `HOST_SCK`, `HOST_MOSI`, and `HOST_CS_N` pass through 2-FF synchronizers and edges are detected in the chip `clk` domain. Real limit to be confirmed after RTL exists.

### Reset and `soft_reset` rules

* **Config reset values:** On `rst_n` (hard reset), all config registers reset to `0` (`CLK_DIV = 0`, `ctrl = 0`, `od_mask = 0`, `side_cfg = 0`).
* **`ctrl[7]` `soft_reset` scope:** Clears sequencer state (`PC`, `X`, `Y`, `OSR`, `ISR`, both FIFOs, delay and bit counters, prescaler, and pin values/`uio_oe` back to reset values: `uio_oe = 0`, `IO0..7` = `1`, `POUT = 0`) while keeping `IMEM`, config registers (`CLK_DIV`, `jmp_pin_sel`, `od_mask`, `side_cfg`), and input synchronizers.

### Command table

(`MOSI` = host to chip, `MISO` = chip to host, `x` = don't care)

* **`0x01` Write IMEM (4 bytes):** `[cmd][xx + addr[5:0]][word[15:8]][word[7:0]]`.
  Write happens at the last bit of byte 4. Silently ignored if `RUN_EN = 1`. `addr[7:6]` ignored (addresses wrap at 64). IMEM is not reset; the host should write NOP (opcode 111) into every unused slot.
* **`0x02` Push TX (2 bytes):** `[cmd][data]`.
  Dropped if TX FIFO is full.
* **`0x03` Pop RX (2 bytes):** `[cmd][MOSI x, MISO = data]`.
  Snapshot of RX FIFO front is taken at the end of the command byte. If empty at that moment, `MISO` returns `0x00` and nothing is removed. If not empty, the byte is removed only after the host has clocked all 8 data bits (aborted read loses no data). Host distinguishes "empty" from "real zero" via the `RX_VALID` pin or the status command (`0x05`).
* **`0x04` Config (6 bytes):** `[cmd][CLK_DIV[15:8]][CLK_DIV[7:0]][ctrl][od_mask][side_cfg]`.
  Applied atomically at the last bit of byte 6. `ctrl[3:0]` = `jmp_pin_sel`, `ctrl[7]` = `soft_reset` (self-clearing), `ctrl[6:4]` are reserved: ignored on write (not stored; send `0`). Allowed any time; recommended while `RUN_EN = 0`. `side_cfg` layout is unchanged from earlier in this spec (`side_cfg[1:0]` = width `N`, `side_cfg[7:4]` = `side_base`).
* **`0x05` Status (3 bytes):** `[cmd][MOSI x, MISO = flags][MOSI x, MISO = PC byte]`.
  One snapshot at the end of the command byte so both bytes are consistent. `flags`: bit 0 `BUSY`, bit 1 `RX_FULL`, bit 2 `RX_VALID`, bit 3 `TX_FULL`, bit 4 `TX_EMPTY`, `bits[7:5] = 0`. `PC byte`: `00 + PC[5:0]`. `PC` is a moment-ago snapshot, for debugging. Note: `BUSY` currently mirrors `RUN_EN`. These flag bits are for the SPI status command only; their order differs from the `uo_out` status pins.

### Worked example

Reading one RX byte: host drops `HOST_CS_N`, clocks 16 bits sending `0x03` then any byte; chip answers `0x00` then the data byte (or `0x00` if empty); host raises `HOST_CS_N`.
