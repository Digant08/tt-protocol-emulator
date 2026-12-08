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

  reg  [15:0] dec_instr;
  reg  [7:0]  dec_side_cfg;
  wire [2:0]  dec_opcode;
  wire [7:0]  dec_operand;
  wire [4:0]  dec_delay;
  wire        dec_side_en;
  wire [2:0]  dec_side_val;
  wire [3:0]  dec_side_base;
  wire [1:0]  dec_side_n;

  // Sequencer subsystem (sync2 -> seq, prescaler -> seq, imem -> seq)
  reg         seq_rst_n = 1'b0;
  reg         seq_soft_reset = 1'b0;
  reg         seq_run_en = 1'b0;
  reg  [15:0] seq_clk_div = 16'd0;
  reg  [7:0]  seq_side_cfg = 8'd0;
  reg  [3:0]  seq_jmp_pin_sel = 4'd0;
  reg  [7:0]  seq_od_mask = 8'd0;
  reg  [11:0] seq_pin_raw = 12'd0;
  reg         seq_imem_we = 1'b0;
  reg  [5:0]  seq_imem_waddr = 6'd0;
  reg  [15:0] seq_imem_wdata = 16'd0;
  reg         seq_host_tx_wr_en = 1'b0;
  reg  [7:0]  seq_host_tx_wr_data = 8'd0;
  reg         seq_host_rx_rd_en = 1'b0;

  wire [7:0]  seq_tx_data;
  wire        seq_tx_full;
  wire        seq_tx_empty;
  wire        seq_rx_full;
  wire        seq_rx_empty;
  wire [7:0]  seq_rx_rd_data;

  wire        seq_tick;
  wire [11:0] seq_pin_synced;
  wire [15:0] seq_instr;
  wire        seq_tx_pop;
  wire        seq_rx_push;
  wire [7:0]  seq_rx_data;
  wire [5:0]  seq_pc;
  wire [7:0]  seq_io_val;
  wire [7:0]  seq_io_oe;
  wire [3:0]  seq_pout;
  wire [7:0]  seq_x;
  wire [7:0]  seq_y;
  wire [7:0]  seq_osr;
  wire [7:0]  seq_isr;
  wire [2:0]  seq_bit_idx;
  wire [4:0]  seq_delay_left;
  wire        seq_stalled;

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

  decode u_decode (
      .instr    (dec_instr),
      .side_cfg (dec_side_cfg),
      .opcode   (dec_opcode),
      .operand  (dec_operand),
      .delay    (dec_delay),
      .side_en  (dec_side_en),
      .side_val (dec_side_val),
      .side_base(dec_side_base),
      .side_n   (dec_side_n)
  );

  prescaler u_seq_prescaler (
      .clk    (clk),
      .rst_n  (seq_rst_n),
      .clr    (seq_soft_reset),
      .en     (seq_run_en),
      .clk_div(seq_clk_div),
      .tick   (seq_tick)
  );

  sync2 #(.W(12)) u_seq_sync2 (
      .clk  (clk),
      .rst_n(seq_rst_n),
      .d    (seq_pin_raw),
      .q    (seq_pin_synced)
  );

  imem u_seq_imem (
      .clk  (clk),
      .we   (seq_imem_we),
      .waddr(seq_imem_waddr),
      .wdata(seq_imem_wdata),
      .raddr(seq_pc),
      .rdata(seq_instr)
  );

  fifo8x8 u_seq_tx_fifo (
      .clk    (clk),
      .rst_n  (seq_rst_n),
      .clr    (seq_soft_reset),
      .wr_en  (seq_host_tx_wr_en),
      .wr_data(seq_host_tx_wr_data),
      .rd_en  (seq_tx_pop),
      .rd_data(seq_tx_data),
      .full   (seq_tx_full),
      .empty  (seq_tx_empty)
  );

  fifo8x8 u_seq_rx_fifo (
      .clk    (clk),
      .rst_n  (seq_rst_n),
      .clr    (seq_soft_reset),
      .wr_en  (seq_rx_push),
      .wr_data(seq_rx_data),
      .rd_en  (seq_host_rx_rd_en),
      .rd_data(seq_rx_rd_data),
      .full   (seq_rx_full),
      .empty  (seq_rx_empty)
  );

  seq u_seq (
      .clk           (clk),
      .rst_n         (seq_rst_n),
      .soft_reset    (seq_soft_reset),
      .run_en        (seq_run_en),
      .tick          (seq_tick),
      .side_cfg      (seq_side_cfg),
      .jmp_pin_sel   (seq_jmp_pin_sel),
      .od_mask       (seq_od_mask),
      .instr         (seq_instr),
      .pin_in        (seq_pin_synced),
      .tx_data       (seq_tx_data),
      .tx_empty      (seq_tx_empty),
      .tx_pop        (seq_tx_pop),
      .rx_full       (seq_rx_full),
      .rx_push       (seq_rx_push),
      .rx_data       (seq_rx_data),
      .pc            (seq_pc),
      .io_val        (seq_io_val),
      .io_oe         (seq_io_oe),
      .pout          (seq_pout),
      .dbg_x         (seq_x),
      .dbg_y         (seq_y),
      .dbg_osr       (seq_osr),
      .dbg_isr       (seq_isr),
      .dbg_bit_idx   (seq_bit_idx),
      .dbg_delay_left(seq_delay_left),
      .dbg_stalled   (seq_stalled)
  );
endmodule
