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

  reg         fifo_clr;
  reg         fifo_wr_en;
  reg  [7:0]  fifo_wr_data;
  reg         fifo_rd_en;
  wire [7:0]  fifo_rd_data;
  wire        fifo_full;
  wire        fifo_empty;

  reg         imem_we;
  reg  [5:0]  imem_waddr;
  reg  [15:0] imem_wdata;
  reg  [5:0]  imem_raddr;
  wire [15:0] imem_rdata;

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

  fifo8x8 u_fifo (
      .clk    (clk),
      .rst_n  (rst_n),
      .clr    (fifo_clr),
      .wr_en  (fifo_wr_en),
      .wr_data(fifo_wr_data),
      .rd_en  (fifo_rd_en),
      .rd_data(fifo_rd_data),
      .full   (fifo_full),
      .empty  (fifo_empty)
  );

  imem u_imem (
      .clk  (clk),
      .we   (imem_we),
      .waddr(imem_waddr),
      .wdata(imem_wdata),
      .raddr(imem_raddr),
      .rdata(imem_rdata)
  );
endmodule
