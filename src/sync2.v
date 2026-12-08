/*
 * Copyright (c) 2026 Digant Panara
 * SPDX-License-Identifier: Apache-2.0
 */

// Two-flip-flop synchronizer for asynchronous external inputs to mitigate
// metastability in the chip clk domain. Adds 2 clocks of input latency and
// resets both stages to 0 on !rst_n to match the golden model.
module sync2 #(
    parameter W = 1
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire [W-1:0] d,
    output reg  [W-1:0] q
);
    reg [W-1:0] m;

    always @(posedge clk) begin
        if (!rst_n) begin
            m <= {W{1'b0}};
            q <= {W{1'b0}};
        end else begin
            m <= d;
            q <= m;
        end
    end
endmodule
