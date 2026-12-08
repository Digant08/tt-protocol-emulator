/*
 * Copyright (c) 2026 Digant Panara
 * SPDX-License-Identifier: Apache-2.0
 */

// Purely combinational instruction field splitter for ISA v1.1 (16-bit word).
// Words are packed as: [15:13] opcode | [12:8] field | [7:0] operand.
// Delay and optional side-set share the 5-bit [12:8] field so side-set pins
// can toggle on the same tick without extra instruction words.
//
// Field split controlled by side_n = side_cfg[1:0] (side_base = side_cfg[7:4]):
//   side_n | field[4:0] layout                  | side_en  | side_val        | delay[4:0]
//   -------+------------------------------------+----------+-----------------+-------------------
//     0    | delay[4:0]                         | 1'b0     | 3'b000          | field[4:0]
//     1    | {side_en, side_val[0], delay[2:0]} | field[4] | {2'b0,field[3]} | {2'b0, field[2:0]}
//     2    | {side_en, side_val[1:0],delay[1:0]}| field[4] | {1'b0,field[3:2]}| {3'b0,field[1:0]}
//     3    | {side_en, side_val[2:0], delay[0]} | field[4] | field[3:1]      | {4'b0, field[0]}
//
// Note: decode only extracts fields; the sequencer decides whether to apply
// side-set (using side_en and side_n) and ignores writes to pin ids 12..15.
module decode (
    input  wire [15:0] instr,
    input  wire [7:0]  side_cfg,
    output wire [2:0]  opcode,
    output wire [7:0]  operand,
    output wire [4:0]  delay,
    output wire        side_en,
    output wire [2:0]  side_val,
    output wire [3:0]  side_base,
    output wire [1:0]  side_n
);
    wire [4:0] field;

    reg [4:0] delay_r;
    reg       side_en_r;
    reg [2:0] side_val_r;

    assign opcode    = instr[15:13];
    assign field     = instr[12:8];
    assign operand   = instr[7:0];
    assign side_base = side_cfg[7:4];
    assign side_n    = side_cfg[1:0];

    always @(*) begin
        case (side_n)
            2'd0: begin
                side_en_r  = 1'b0;
                side_val_r = 3'b000;
                delay_r    = field[4:0];
            end
            2'd1: begin
                side_en_r  = field[4];
                side_val_r = {2'b00, field[3]};
                delay_r    = {2'b00, field[2:0]};
            end
            2'd2: begin
                side_en_r  = field[4];
                side_val_r = {1'b0, field[3:2]};
                delay_r    = {3'b000, field[1:0]};
            end
            default: begin
                side_en_r  = field[4];
                side_val_r = field[3:1];
                delay_r    = {4'b0000, field[0]};
            end
        endcase
    end

    assign delay    = delay_r;
    assign side_en  = side_en_r;
    assign side_val = side_val_r;

    // Suppress unused-bit warning on reserved side_cfg[3:2]
    wire _unused = &{side_cfg[3:2], 1'b0};
endmodule
