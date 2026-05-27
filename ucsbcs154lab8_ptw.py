import pyrtl

main_memory = pyrtl.MemBlock(bitwidth=32, addrwidth=32, name="main_mem")

virtual_addr_i        = pyrtl.Input(bitwidth=32, name="virtual_addr_i")
new_req_i             = pyrtl.Input(bitwidth=1,  name="new_req_i")
reset_i               = pyrtl.Input(bitwidth=1,  name="reset_i")
req_type_i            = pyrtl.Input(bitwidth=1,  name="req_type_i")

physical_addr_o       = pyrtl.Output(bitwidth=32,name="physical_addr_o")
dirty_o               = pyrtl.Output(bitwidth=1, name="dirty_o")
valid_o               = pyrtl.Output(bitwidth=1, name="valid_o")
ref_o                 = pyrtl.Output(bitwidth=1, name="ref_o")
error_code_o          = pyrtl.Output(bitwidth=3, name="error_code_o")
finished_walk_o       = pyrtl.Output(bitwidth=1, name="finished_walk_o")

page_fault          = pyrtl.WireVector(bitwidth=1, name="page_fault")
state               = pyrtl.Register(bitwidth=2, name="state")
base_register       = pyrtl.Const(0x3FFBFF, bitwidth=22)

addr_reg         = pyrtl.Register(bitwidth=32, name="addr_reg")
virtual_addr_reg = pyrtl.Register(bitwidth=32, name="virtual_addr_reg")

# Step 1 : Split input into the three offsets

offset1 = virtual_addr_i[22:32]
offset2 = virtual_addr_i[12:22]
offset3 = virtual_addr_i[0:12]

offset2_lat = virtual_addr_reg[12:22]
offset3_lat = virtual_addr_reg[0:12]

mem_out = main_memory[addr_reg]

mem_valid    = mem_out[31]
mem_dirty    = mem_out[30]
mem_ref      = mem_out[29]
mem_writable = mem_out[28]
mem_readable = mem_out[27]
mem_l1_next  = mem_out[0:22]
mem_l2_phys  = mem_out[0:20]

page_fault <<= (state != 0) & ~mem_valid

# Step 2 : UPDATE STATE according to state diagram in instructions

with pyrtl.conditional_assignment:
    with reset_i:
        state.next |= 0
        addr_reg.next |= 0
        virtual_addr_reg.next |= virtual_addr_reg
    with pyrtl.otherwise:
        with state == 0:
            with new_req_i:
                state.next |= 1
                addr_reg.next |= pyrtl.concat(base_register, offset1)
                virtual_addr_reg.next |= virtual_addr_i
            with pyrtl.otherwise:
                state.next |= 0
                addr_reg.next |= addr_reg
                virtual_addr_reg.next |= virtual_addr_reg
        with state == 1:
            with page_fault:
                state.next |= 0
                addr_reg.next |= 0
                virtual_addr_reg.next |= virtual_addr_reg
            with pyrtl.otherwise:
                state.next |= 2
                addr_reg.next |= pyrtl.concat(mem_l1_next, offset2_lat)
                virtual_addr_reg.next |= virtual_addr_reg
        with state == 2:
            state.next |= 0
            addr_reg.next |= 0
            virtual_addr_reg.next |= virtual_addr_reg

# Step 3 : Determine physical address by walking the page table structure

write_error = (state == 2) & ~page_fault & req_type_i & ~mem_writable
read_error  = (state == 2) & ~page_fault & ~req_type_i & ~mem_readable

translation_success = (state == 2) & ~page_fault

# Step 4 : Determine the outputs based on the last level of the page table walk

is_active_output = (state != 0) & ~reset_i

valid_o <<= pyrtl.select(is_active_output, falsecase=pyrtl.Const(0, 1), truecase=mem_valid)
dirty_o <<= pyrtl.select(is_active_output, falsecase=pyrtl.Const(0, 1), truecase=mem_dirty)
ref_o   <<= pyrtl.select(is_active_output, falsecase=pyrtl.Const(0, 1), truecase=mem_ref)

physical_addr_o <<= pyrtl.select(
    translation_success & ~reset_i,
    falsecase=pyrtl.Const(0, 32),
    truecase=pyrtl.concat(mem_l2_phys, offset3_lat)
)

raw_error_code = pyrtl.select(
    page_fault,
    falsecase=pyrtl.select(
        write_error,
        falsecase=pyrtl.select(
            read_error,
            falsecase=pyrtl.Const(0, 3),
            truecase=pyrtl.Const(4, 3)
        ),
        truecase=pyrtl.Const(2, 3)
    ),
    truecase=pyrtl.Const(1, 3)
)

error_code_o <<= pyrtl.select(reset_i, falsecase=raw_error_code, truecase=pyrtl.Const(0, 3))

raw_finished_walk = ((state == 1) & page_fault) | (state == 2)
finished_walk_o <<= pyrtl.select(reset_i, falsecase=raw_finished_walk, truecase=pyrtl.Const(0, 1))


if __name__ == "__main__":

    """
    These memory addresses correspond to the test that we walk through in the instructions
    This just does a basic walk from the first level to the last level where no errors should occur
    """
    memory = {
        4293918528: 0xC43FFC6B,
        4294029192: 0xAC061D26,
        1641180595: 0xDEADBEEF
    }

    sim_trace = pyrtl.SimulationTrace()
    sim = pyrtl.Simulation(tracer=sim_trace, memory_value_map={main_memory: memory})

    for i in range(3):
        sim.step({
            new_req_i: 1,
            reset_i: 0,
            virtual_addr_i: 0xD0388DB3,
            req_type_i: 0
    })

    sim_trace.render_trace(symbol_len=20)

    assert (sim_trace.trace["physical_addr_o"][-1] == 0x61d26db3)
    assert (sim_trace.trace["error_code_o"][-1] == 0x0)
    assert (sim_trace.trace["dirty_o"][-1] == 0x0)

    def reset_sim(sim):
        sim.step({new_req_i: 0, reset_i: 1, virtual_addr_i: 0, req_type_i: 0})
        
    sim_trace = pyrtl.SimulationTrace()
    sim = pyrtl.Simulation(tracer=sim_trace, memory_value_map={main_memory: memory})

    print("Running testCorrectReadableSignalAndErrorCode...")
    reset_sim(sim)
    sim.step({new_req_i: 1, reset_i: 0, virtual_addr_i: 0xD0389DB3, req_type_i: 0})
    sim.step({new_req_i: 0, reset_i: 0, virtual_addr_i: 0xD0389DB3, req_type_i: 0})
    sim.step({new_req_i: 0, reset_i: 0, virtual_addr_i: 0xD0389DB3, req_type_i: 0})
    assert sim_trace.trace["error_code_o"][-1] == 4
    assert sim_trace.trace["physical_addr_o"][-1] != 0 # Should evaluate the translation anyway

    print("Running testCorrectWritableSignalAndErrorCode...")
    reset_sim(sim)
    sim.step({new_req_i: 1, reset_i: 0, virtual_addr_i: 0xD0388DB3, req_type_i: 1})
    sim.step({new_req_i: 0, reset_i: 0, virtual_addr_i: 0xD0388DB3, req_type_i: 1})
    sim.step({new_req_i: 0, reset_i: 0, virtual_addr_i: 0xD0388DB3, req_type_i: 1})
    assert sim_trace.trace["error_code_o"][-1] == 2
    assert sim_trace.trace["physical_addr_o"][-1] != 0

    print("Running testCorrectSequence (Reset Mid-Walk)...")
    reset_sim(sim)
    sim.step({new_req_i: 1, reset_i: 0, virtual_addr_i: 0xD0388DB3, req_type_i: 0}) # Cycle 0
    sim.step({new_req_i: 0, reset_i: 0, virtual_addr_i: 0xD0388DB3, req_type_i: 0}) # Cycle 1
    sim.step({new_req_i: 0, reset_i: 1, virtual_addr_i: 0xD0388DB3, req_type_i: 0}) # Cycle 2 (Reset forced)
    assert sim_trace.trace["finished_walk_o"][-1] == 0
    assert sim_trace.trace["error_code_o"][-1] == 0
    
    print("Running testReqNewAfterCycleOne...")
    reset_sim(sim)
    sim.step({new_req_i: 1, reset_i: 0, virtual_addr_i: 0xD0388DB3, req_type_i: 0}) # State 0
    sim.step({new_req_i: 1, reset_i: 0, virtual_addr_i: 0xD0388DB3, req_type_i: 0}) # State 1: new_req_i should be safely ignored
    sim.step({new_req_i: 0, reset_i: 0, virtual_addr_i: 0xD0388DB3, req_type_i: 0}) # State 2
    assert sim_trace.trace["finished_walk_o"][-1] == 1
