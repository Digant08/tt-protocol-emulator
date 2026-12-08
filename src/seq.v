/*
 * Copyright (c) 2026 Digant Panara
 * SPDX-License-Identifier: Apache-2.0
 */

// Protocol emulator sequencer (ISA v1.1 — full instruction set).
// Built and verified incrementally against model/emulator.py:
//   Stage 1: SET (000), delay, side-set, PC wrap, soft_reset, run_en gating.
//   Stage 2: OUT (001) and IN (010) with bit_idx counter, X, Y, OSR, ISR.
//   Stage 3: WAIT (011), JMPA (100), MOV (101), JMPB (110), stalls, FIFO pulses.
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
    localparam [2:0] OP_SET  = 3'b000;
    localparam [2:0] OP_OUT  = 3'b001;
    localparam [2:0] OP_IN   = 3'b010;
    localparam [2:0] OP_WAIT = 3'b011;
    localparam [2:0] OP_JMPA = 3'b100;
    localparam [2:0] OP_MOV  = 3'b101;
    localparam [2:0] OP_JMPB = 3'b110;

    localparam [3:0] DEST_X = 4'd13;
    localparam [3:0] DEST_Y = 4'd14;

    localparam [1:0] JA_ALWAYS = 2'd0;
    localparam [1:0] JA_XDEC   = 2'd1;
    localparam [1:0] JA_YDEC   = 2'd2;
    localparam [1:0] JA_TXE    = 2'd3;

    localparam [1:0] JB_PIN1 = 2'd0;
    localparam [1:0] JB_PIN0 = 2'd1;
    localparam [1:0] JB_XNZ  = 2'd2;
    localparam [1:0] JB_XZ   = 2'd3;

    localparam [1:0] MOV_X    = 2'd0;
    localparam [1:0] MOV_Y    = 2'd1;
    localparam [1:0] MOV_PULL = 2'd2;
    localparam [1:0] MOV_PUSH = 2'd3;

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

    // Operand field slices
    wire       set_tgt = operand[7];
    wire       set_val = operand[6];
    wire [3:0] set_pid = operand[3:0];

    wire [3:0] shift_pid = operand[7:4];
    wire       shift_msb = operand[3];
    wire [2:0] shift_nm1 = operand[2:0];

    wire       wait_lvl = operand[7];
    wire [3:0] wait_pid = operand[3:0];

    wire [1:0] jmp_cond   = operand[7:6];
    wire [5:0] jmp_target = operand[5:0];

    wire [1:0] mov_sub = operand[7:6];
    wire [7:0] mov_imm = {2'b00, operand[5:0]};

    // 5-bit side-set pin indices prevent 4-bit wrap (e.g., 15+1 wrapping to 0)
    wire [4:0] sb0 = {1'b0, side_base};
    wire [4:0] sb1 = {1'b0, side_base} + 5'd1;
    wire [4:0] sb2 = {1'b0, side_base} + 5'd2;

    // 12-to-1 pin read mux (ids 12..15 read as 0)
    wire wait_pin_val = (wait_pid < 4'd12) ? pin_in[wait_pid] : 1'b0;
    wire jmp_pin_val  = (jmp_pin_sel < 4'd12) ? pin_in[jmp_pin_sel] : 1'b0;

    reg [5:0] next_pc;
    reg [7:0] next_io_val;
    reg [7:0] next_io_oe;
    reg [3:0] next_pout;
    reg [7:0] next_x;
    reg [7:0] next_y;
    reg [7:0] next_osr;
    reg [7:0] next_isr;
    reg [2:0] next_bit_idx;
    reg [4:0] next_delay_left;

    reg       stall;
    reg       taken;
    reg       tx_pop_r;
    reg       rx_push_r;
    reg       out_bit;
    reg       in_bit;
    reg [7:0] shift_base;

    assign tx_pop      = rst_n && !soft_reset && tx_pop_r;
    assign rx_push     = rst_n && !soft_reset && rx_push_r;
    assign rx_data     = dbg_isr;
    assign dbg_stalled = rst_n && !soft_reset && stall;

    always @(*) begin
        next_pc         = pc;
        next_io_val     = io_val;
        next_io_oe      = io_oe;
        next_pout       = pout;
        next_x          = dbg_x;
        next_y          = dbg_y;
        next_osr        = dbg_osr;
        next_isr        = dbg_isr;
        next_bit_idx    = dbg_bit_idx;
        next_delay_left = dbg_delay_left;

        stall      = 1'b0;
        taken      = 1'b0;
        tx_pop_r   = 1'b0;
        rx_push_r  = 1'b0;
        out_bit    = 1'b0;
        in_bit     = 1'b0;
        shift_base = 8'd0;

        if (run_en && tick) begin
            if (dbg_delay_left != 5'd0) begin
                next_delay_left = dbg_delay_left - 5'd1;
            end else begin
                case (opcode)
                    OP_SET: begin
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
                        next_pc = pc + 6'd1;
                    end

                    OP_OUT: begin
                        if (shift_msb) begin
                            out_bit  = dbg_osr[7];
                            next_osr = {dbg_osr[6:0], 1'b0};
                        end else begin
                            out_bit  = dbg_osr[0];
                            next_osr = {1'b0, dbg_osr[7:1]};
                        end

                        if (shift_pid == DEST_X) begin
                            shift_base = (dbg_bit_idx == 3'd0) ? 8'd0 : dbg_x;
                            next_x     = shift_msb ? {shift_base[6:0], out_bit}
                                                   : {out_bit, shift_base[7:1]};
                        end else if (shift_pid == DEST_Y) begin
                            shift_base = (dbg_bit_idx == 3'd0) ? 8'd0 : dbg_y;
                            next_y     = shift_msb ? {shift_base[6:0], out_bit}
                                                   : {out_bit, shift_base[7:1]};
                        end else if (shift_pid < 4'd8) begin
                            next_io_val[shift_pid[2:0]] = out_bit;
                        end else if (shift_pid < 4'd12) begin
                            next_pout[shift_pid[1:0]] = out_bit;
                        end

                        if (dbg_bit_idx == shift_nm1) begin
                            next_bit_idx = 3'd0;
                            next_pc      = pc + 6'd1;
                        end else begin
                            next_bit_idx = dbg_bit_idx + 3'd1;
                        end
                    end

                    OP_IN: begin
                        in_bit   = (shift_pid < 4'd12) ? pin_in[shift_pid] : 1'b0;
                        next_isr = shift_msb ? {dbg_isr[6:0], in_bit}
                                             : {in_bit, dbg_isr[7:1]};

                        if (dbg_bit_idx == shift_nm1) begin
                            next_bit_idx = 3'd0;
                            next_pc      = pc + 6'd1;
                        end else begin
                            next_bit_idx = dbg_bit_idx + 3'd1;
                        end
                    end

                    OP_WAIT: begin
                        if (wait_pin_val != wait_lvl) begin
                            stall = 1'b1;
                        end else begin
                            next_pc = pc + 6'd1;
                        end
                    end

                    OP_JMPA: begin
                        case (jmp_cond)
                            JA_ALWAYS: taken = 1'b1;
                            JA_XDEC: begin
                                taken  = (dbg_x != 8'd0);
                                next_x = dbg_x - 8'd1;
                            end
                            JA_YDEC: begin
                                taken  = (dbg_y != 8'd0);
                                next_y = dbg_y - 8'd1;
                            end
                            JA_TXE: taken = tx_empty;
                        endcase
                        next_pc = taken ? jmp_target : (pc + 6'd1);
                    end

                    OP_JMPB: begin
                        case (jmp_cond)
                            JB_PIN1: taken = (jmp_pin_val == 1'b1);
                            JB_PIN0: taken = (jmp_pin_val == 1'b0);
                            JB_XNZ:  taken = (dbg_x != 8'd0);
                            JB_XZ:   taken = (dbg_x == 8'd0);
                        endcase
                        next_pc = taken ? jmp_target : (pc + 6'd1);
                    end

                    OP_MOV: begin
                        case (mov_sub)
                            MOV_X: begin
                                next_x  = mov_imm;
                                next_pc = pc + 6'd1;
                            end
                            MOV_Y: begin
                                next_y  = mov_imm;
                                next_pc = pc + 6'd1;
                            end
                            MOV_PULL: begin
                                if (!tx_empty) begin
                                    next_osr = tx_data;
                                    next_pc  = pc + 6'd1;
                                    tx_pop_r = 1'b1;
                                end else begin
                                    stall = 1'b1;
                                end
                            end
                            MOV_PUSH: begin
                                if (!rx_full) begin
                                    next_isr  = 8'd0;
                                    next_pc   = pc + 6'd1;
                                    rx_push_r = 1'b1;
                                end else begin
                                    stall = 1'b1;
                                end
                            end
                        endcase
                    end

                    default: begin
                        // 111 reserved: 1-tick NOP
                        next_pc = pc + 6'd1;
                    end
                endcase

                // Side-set applied on every evaluation (including stall ticks and every OUT/IN bit)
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

                if (!stall) begin
                    next_delay_left = delay;
                end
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
            dbg_x          <= next_x;
            dbg_y          <= next_y;
            dbg_osr        <= next_osr;
            dbg_isr        <= next_isr;
            dbg_bit_idx    <= next_bit_idx;
            dbg_delay_left <= next_delay_left;
        end
    end
endmodule
