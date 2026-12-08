# Makefile for unit tests (prescaler, sync2, fifo8x8, imem, decode, seq)
SIM ?= icarus
FST ?= -fst
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../../src
PROJECT_SOURCES = prescaler.v sync2.v fifo8x8.v imem.v decode.v seq.v

SIM_BUILD = sim_build/rtl
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))
VERILOG_SOURCES += $(PWD)/tb_unit.v

COMPILE_ARGS += -I$(SRC_DIR)

TOPLEVEL = tb_unit
COCOTB_TEST_MODULES = test_unit,test_fifo,test_imem,test_decode,test_seq

include $(shell cocotb-config --makefiles)/Makefile.sim
