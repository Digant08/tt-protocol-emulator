`default_nettype none
`timescale 1ns / 1ps

module tb_unit ();
  initial begin
    $dumpfile("tb_unit.fst");
    $dumpvars(0, tb_unit);
    #1;
  end

  reg         clk;
  reg         rst_n;
  reg         clr;
  reg         en;
  reg  [15:0] clk_div;
  wire        tick;

  reg  [11:0] sync_d;
  wire [11:0] sync_q;

  prescaler u_prescaler (
      .clk    (clk),
      .rst_n  (rst_n),
      .clr    (clr),
      .en     (en),
      .clk_div(clk_div),
      .tick   (tick)
  );

  sync2 #(.W(12)) u_sync2 (
      .clk  (clk),
      .rst_n(rst_n),
      .d    (sync_d),
      .q    (sync_q)
  );
endmodule
