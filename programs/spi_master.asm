; SPI master, mode 0 (CPOL=0, CPHA=0), MSB first, 8 bits per transfer.
; SCK=IO0 (side-set pin), MOSI=IO1, MISO=IO2, CS_N=IO3.
; Host pushes a byte to TX FIFO; the received byte appears in the RX FIFO.
; Half period = H+2 ticks, so SCK period = 2*(H+2)*(CLK_DIV+1) clocks.
.equ H 1
.side_set 1 0
        set IO0, 0                  ; SCK idle low (before enabling the driver)
        set IO1, 0
        set IO3, 1                  ; CS_N idle high
        set oe IO0, 1
        set oe IO1, 1
        set oe IO3, 1
next:   pull                        ; stalls until the host pushes a byte
        set IO3, 0 H                ; assert CS_N, short setup time
        mov x, 7                    ; 8 bits
bit:    out IO1, 1, msb side 0 H+1  ; drive MOSI while SCK low  (low  = H+2 ticks)
        in  IO2, 1, msb side 1 H    ; SCK rises, sample MISO     (high = H+2 ticks)
        jmp x--, bit
        set IO3, 1 side 0 H         ; SCK back low, release CS_N
        push                        ; received byte -> RX FIFO
        jmp always, next
