; I2C master: for each byte pushed to the TX FIFO, send START, the byte (MSB first),
; read the ACK bit, send STOP, and push the ACK bit (0 = ACK, 1 = NACK) to the RX FIFO.
; SDA=IO0, SCL=IO1 (side-set pin).  Both must be open-drain: write_config od_mask=0b11.
; Bit phase = Q+1 ticks.  Pull-ups live on the Pmod.
.equ Q 1
.side_set 1 1
        set IO0, 1 side 1               ; release SDA and SCL (bus idle)
next:   pull                            ; wait for a byte
        set IO0, 0 side 1 Q             ; START: SDA falls while SCL high
        mov x, 7
bit:    nop side 0 Q                    ; SCL low
        out IO0, 1, msb side 0 Q        ; present next data bit while SCL low
        nop side 1 Q                    ; SCL high, data stable
        jmp x--, bit
        nop side 0 Q                    ; 9th clock: SCL low
        set IO0, 1 side 0 Q             ; release SDA so the slave can ACK
        nop side 1 Q                    ; SCL high
        in IO0, 1, msb side 1 Q         ; sample ACK (0 = ACK)
        nop side 0 Q                    ; SCL low
        set IO0, 0 side 0 Q             ; SDA low before STOP
        nop side 1 Q                    ; SCL high
        set IO0, 1 side 1 Q             ; STOP: SDA rises while SCL high
        push                            ; ACK bit -> RX FIFO
        jmp always, next
