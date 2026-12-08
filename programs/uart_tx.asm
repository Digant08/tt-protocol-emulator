; UART transmitter, 8N1, LSB first, TX on IO0.
; Bit time = (D+1) ticks = (D+1)*(CLK_DIV+1) clocks.  Override D with -D D=n.
; Host pushes bytes into the TX FIFO; the program sends each one.
.equ D 3
        set IO0, 1          ; idle high
        set oe IO0, 1       ; drive the line
next:   pull                ; wait for a byte (stalls while TX FIFO is empty)
        set IO0, 0 D        ; start bit
        out IO0, 8, lsb D   ; 8 data bits, LSB first
        set IO0, 1 D        ; stop bit
        jmp always, next
