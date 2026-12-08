/*
 * Copyright (c) 2026 Digant Panara
 * SPDX-License-Identifier: Apache-2.0
 */

// 64-entry x 16-bit flip-flop instruction memory (IMEM) with synchronous write
// and combinational read (rdata = mem[raddr]).
// Combinational read avoids fetch latency so instructions execute on the same
// tick as fetch, matching the golden model's imem[pc] lookup.
// There is no reset: this matches ISA v1.1 and saves area (ASIC flip-flops
// power up in an unknown state until loaded). The "only write while RUN_EN=0"
// rule is enforced by the host SPI interface, not inside imem; the host driver
// should fill any unused slots with NOP (opcode 111) after reset.
module imem (
    input  wire        clk,
    input  wire        we,
    input  wire [5:0]  waddr,
    input  wire [15:0] wdata,
    input  wire [5:0]  raddr,
    output wire [15:0] rdata
);
    reg [15:0] mem [0:63];

    always @(posedge clk) begin
        if (we) begin
            mem[waddr] <= wdata;
        end
    end

    assign rdata = mem[raddr];
endmodule
