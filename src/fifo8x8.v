/*
 * Copyright (c) 2026 Digant Panara
 * SPDX-License-Identifier: Apache-2.0
 */

// 8-entry x 8-bit synchronous FIFO (matches ISA v1.1 FIFO_DEPTH = 8 for TX/RX).
// A FIFO buffers bytes in first-in, first-out order using 3-bit write/read
// pointers (wp, rp) that wrap naturally modulo 8.
// Storage mem is NOT reset on !rst_n or clr because empty (count == 0) masks
// rd_data to 8'h00 until valid entries are written.
// Accept rules: writes succeed only when !full; reads succeed only when !empty.
// If full and both wr_en and rd_en assert on the same clock, the read occurs
// and the write is dropped (count decrements from 8 to 7).
module fifo8x8 (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       clr,
    input  wire       wr_en,
    input  wire [7:0] wr_data,
    input  wire       rd_en,
    output wire [7:0] rd_data,
    output wire       full,
    output wire       empty
);
    reg [7:0] mem [0:7];
    reg [2:0] wp;
    reg [2:0] rp;
    reg [3:0] count;

    wire wr_ok;
    wire rd_ok;

    assign full    = (count == 4'd8);
    assign empty   = (count == 4'd0);
    assign wr_ok   = wr_en && !full;
    assign rd_ok   = rd_en && !empty;
    assign rd_data = empty ? 8'h00 : mem[rp];

    always @(posedge clk) begin
        if (!rst_n || clr) begin
            wp    <= 3'd0;
            rp    <= 3'd0;
            count <= 4'd0;
        end else begin
            if (wr_ok) begin
                mem[wp] <= wr_data;
                wp      <= wp + 3'd1;
            end
            if (rd_ok) begin
                rp <= rp + 3'd1;
            end
            case ({wr_ok, rd_ok})
                2'b10:   count <= count + 4'd1;
                2'b01:   count <= count - 4'd1;
                default: count <= count;
            endcase
        end
    end
endmodule
