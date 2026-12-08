/*
 * Copyright (c) 2026 Digant Panara
 * SPDX-License-Identifier: Apache-2.0
 */

// 16-bit clock prescaler generating single-cycle tick pulses every (clk_div + 1) clocks.
// Synchronous active-low reset (rst_n). clr (from soft_reset) clears cnt to 0
// without modifying the external clk_div configuration register.
module prescaler (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        clr,
    input  wire [15:0] clk_div,
    output wire        tick
);
    reg [15:0] cnt;

    assign tick = (cnt >= clk_div);

    always @(posedge clk) begin
        if (!rst_n || clr) begin
            cnt <= 16'd0;
        end else if (tick) begin
            cnt <= 16'd0;
        end else begin
            cnt <= cnt + 16'd1;
        end
    end
endmodule
