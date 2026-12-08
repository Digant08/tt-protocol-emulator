"""Byte-level Python model of the host SPI wire protocol (ISA v1.1, Section 8).

Simulates single CS_N-low transactions over HOST_MOSI / HOST_MISO (SPI mode 0,
MSB-first) on top of an Emulator instance, acting as the reference that the
future Verilog host SPI interface will be verified against.

Supported commands:
  0x01  Write IMEM (4 bytes): [cmd][xx+addr[5:0]][word_hi][word_lo] (RUN_EN=0)
  0x02  Push TX    (2 bytes): [cmd][data] (dropped if TX FIFO full)
  0x03  Pop RX     (2 bytes): [cmd][x -> data or 0x00 if empty]
  0x04  Config     (6 bytes): [cmd][clk_div_hi][clk_div_lo][ctrl][od_mask][side_cfg]
  0x05  Status     (3 bytes): [cmd][x -> flags][x -> {2'b00, PC[5:0]}]

Unused IMEM slots are filled with 0xE000 (opcode 111 reserved NOP: 1 tick,
no pin or side-set effect regardless of side_cfg).
"""

from model.emulator import IMEM_DEPTH

NOP_WORD = 0xE000

CMD_WRITE_IMEM = 0x01
CMD_PUSH_TX = 0x02
CMD_POP_RX = 0x03
CMD_CONFIG = 0x04
CMD_STATUS = 0x05


class HostSPI:
    """Byte-level SPI transaction model bound to an Emulator instance."""

    def __init__(self, emu):
        self.emu = emu

    def transfer(self, mosi_bytes):
        """Simulate one CS_N-low SPI transaction and return equal-length MISO list."""
        mosi = [b & 0xFF for b in mosi_bytes]
        n = len(mosi)
        miso = [0] * n
        if n == 0:
            return miso

        cmd = mosi[0]

        if cmd == CMD_WRITE_IMEM:
            if n >= 4 and not self.emu.run_en:
                addr = mosi[1] & 0x3F
                word = (mosi[2] << 8) | mosi[3]
                self.emu.load_imem(addr, word)

        elif cmd == CMD_PUSH_TX:
            if n >= 2:
                self.emu.tx_push(mosi[1])

        elif cmd == CMD_POP_RX:
            if n >= 2:
                val = self.emu.rx_pop()
                miso[1] = 0x00 if val is None else val

        elif cmd == CMD_CONFIG:
            if n >= 6:
                clk_div = (mosi[1] << 8) | mosi[2]
                ctrl = mosi[3]
                od_mask = mosi[4]
                side_cfg = mosi[5]
                self.emu.write_config(clk_div, ctrl, od_mask, side_cfg)

        elif cmd == CMD_STATUS:
            st = self.emu.status()
            flags = (
                (st["busy"] << 0)
                | (st["rx_full"] << 1)
                | (st["rx_valid"] << 2)
                | (st["tx_full"] << 3)
                | (st["tx_empty"] << 4)
            )
            if n >= 2:
                miso[1] = flags
            if n >= 3:
                miso[2] = st["pc"] & 0x3F

        return miso

    def write_imem(self, addr, word):
        """Send 0x01 Write IMEM transaction."""
        self.transfer([CMD_WRITE_IMEM, addr & 0xFF, (word >> 8) & 0xFF, word & 0xFF])

    def push_tx(self, b):
        """Send 0x02 Push TX FIFO transaction."""
        self.transfer([CMD_PUSH_TX, b & 0xFF])

    def pop_rx(self):
        """Send 0x03 Pop RX FIFO transaction; returns 0x00 if empty."""
        return self.transfer([CMD_POP_RX, 0x00])[1]

    def config(self, clk_div, ctrl=0, od_mask=0, side_cfg=0):
        """Send 0x04 Write Config transaction."""
        self.transfer([
            CMD_CONFIG,
            (clk_div >> 8) & 0xFF,
            clk_div & 0xFF,
            ctrl & 0xFF,
            od_mask & 0xFF,
            side_cfg & 0xFF,
        ])

    def status(self):
        """Send 0x05 Status transaction and return unpacked status dict."""
        resp = self.transfer([CMD_STATUS, 0x00, 0x00])
        flags = resp[1]
        return {
            "busy": (flags >> 0) & 1,
            "rx_full": (flags >> 1) & 1,
            "rx_valid": (flags >> 2) & 1,
            "tx_full": (flags >> 3) & 1,
            "tx_empty": (flags >> 4) & 1,
            "pc": resp[2] & 0x3F,
        }

    def load_program(self, words):
        """Load words at 0.. and fill remaining IMEM slots up to 64 with NOP (0xE000)."""
        words = list(words)
        if len(words) > IMEM_DEPTH:
            raise ValueError(f"program has {len(words)} words, IMEM holds {IMEM_DEPTH}")
        if self.emu.run_en:
            raise RuntimeError("cannot load program while RUN_EN is True")
        for addr, word in enumerate(words):
            self.write_imem(addr, word)
        for addr in range(len(words), IMEM_DEPTH):
            self.write_imem(addr, NOP_WORD)
