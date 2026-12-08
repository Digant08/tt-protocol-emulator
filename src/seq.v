/*
 * Copyright (c) 2026 Digant Panara
 * SPDX-License-Identifier: Apache-2.0
 */

// Protocol emulator sequencer (ISA v1.1).
// Built and verified incrementally against model/emulator.py:
//   Stage 1: SET (000), delay, side-set, PC wrap, soft_reset, run_en gating;
//            opcodes 001..111 currently execute as 1-tick NOPs.
module seq (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        soft_reset,   // 1-clock pulse; clears sequencer state only
    input  wire        run_en,       // already synchronized
    input  wire        tick,         // from prescaler (run_en already applied there)
    input  wire [7:0]  side_cfg,
    input  wire [3:0]  jmp_pin_sel,
    input  wire [7:0]  od_mask,
    input  wire [15:0] instr,        // IMEM word at pc (combinational read)
    input  wire [11:0] pin_in,       // synchronized: [7:0]=IO0..7, [11:8]=PIN0..3
    input  wire [7:0]  tx_data,
    input  wire        tx_empty,
    output wire        tx_pop,
    input  wire        rx_full,
    output wire        rx_push,
    output wire [7:0]  rx_data,
    output reg  [5:0]  pc,
    output reg  [7:0]  io_val,
    output reg  [7:0]  io_oe,
    output reg  [3:0]  pout,
    // Debug outputs for cycle-exact verification
    output reg  [7:0]  dbg_x,
    output reg  [7:0]  dbg_y,
    output reg  [7:0]  dbg_osr,
    output reg  [7:0]  dbg_isr,
    output reg  [2:0]  dbg_bit_idx,
    output reg  [4:0]  dbg_delay_left,
    output wire        dbg_stalled
);
    localparam [2:0] OP_SET = 3'b000;

    wire [2:0] opcode;
    wire [7:0] operand;
    wire [4:0] delay;
    wire       side_en;
    wire [2:0] side_val;
    wire [3:0] side_base;
    wire [1:0] side_n;

    decode u_decode (
        .instr    (instr),
        .side_cfg (side_cfg),
        .opcode   (opcode),
        .operand  (operand),
        .delay    (delay),
        .side_en  (side_en),
        .side_val (side_val),
        .side_base(side_base),
        .side_n   (side_n)
    );

    wire       set_tgt = operand[7];
    wire       set_val = operand[6];
    wire [3:0] set_pid = operand[3:0];

    wire [4:0] sb0 = {1'b0, side_base};
    wire [4:0] sb1 = {1'b0, side_base} + 5'd1;
    wire [4:0] sb2 = {1'b0, side_base} + 5'd2;

    reg [5:0] next_pc;
    reg [7:0] next_io_val;
    reg [7:0] next_io_oe;
    reg [3:0] next_pout;
    reg [4:0] next_delay_left;

    assign tx_pop      = 1'b0;
    assign rx_push     = 1'b0;
    assign rx_data     = dbg_isr;
    assign dbg_stalled = 1'b0;

    always @(*) begin
        next_pc         = pc;
        next_io_val     = io_val;
        next_io_oe      = io_oe;
        next_pout       = pout;
        next_delay_left = dbg_delay_left;

        if (run_en && tick) begin
            if (dbg_delay_left != 5'd0) begin
                next_delay_left = dbg_delay_left - 5'd1;
            end else begin
                // Main instruction effect (Stage 1: SET only; others act as 1-tick NOP)
                if (opcode == OP_SET) begin
                    if (!set_tgt) begin
                        if (set_pid < 4'd8) begin
                            next_io_val[set_pid[2:0]] = set_val;
                        end else if (set_pid < 4'd12) begin
                            next_pout[set_pid[1:0]] = set_val;
                        end
                    end else begin
                        if ((set_pid < 4'd8) && !od_mask[set_pid[2:0]]) begin
                            next_io_oe[set_pid[2:0]] = set_val;
                        end
                    end
                end

                // Side-set applied after main effect so it wins on pin conflict
                if (side_en) begin
                    if (side_n >= 2'd1) begin
                        if (sb0 < 5'd8)
                            next_io_val[sb0[2:0]] = side_val[0];
                        else if (sb0 < 5'd12)
                            next_pout[sb0[1:0]] = side_val[0];
                    end
                    if (side_n >= 2'd2) begin
                        if (sb1 < 5'd8)
                            next_io_val[sb1[2:0]] = side_val[1];
                        else if (sb1 < 5'd12)
                            next_pout[sb1[1:0]] = side_val[1];
                    end
                    if (side_n == 2'd3) begin
                        if (sb2 < 5'd8)
                            next_io_val[sb2[2:0]] = side_val[2];
                        else if (sb2 < 5'd12)
                            next_pout[sb2[1:0]] = side_val[2];
                    end
                end

                next_pc         = pc + 6'd1;
                next_delay_left = delay;
            end
        end
    end

    always @(posedge clk) begin
        if (!rst_n || soft_reset) begin
            pc             <= 6'd0;
            io_val         <= 8'hFF;
            io_oe          <= 8'h00;
            pout           <= 4'h0;
            dbg_x          <= 8'd0;
            dbg_y          <= 8'd0;
            dbg_osr        <= 8'd0;
            dbg_isr        <= 8'd0;
            dbg_bit_idx    <= 3'd0;
            dbg_delay_left <= 5'd0;
        end else begin
            pc             <= next_pc;
            io_val         <= next_io_val;
            io_oe          <= next_io_oe;
            pout           <= next_pout;
            dbg_delay_left <= next_delay_left;
        end
    end

    // Unused inputs in Stage 1 (consumed in Stages 2 & 3)
    wire _unused_stage1 = &{jmp_pin_sel, pin_in, tx_data, tx_empty, rx_full,
                            operand[5:4], 1'b0};
endmodule
