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

query_addr = pyrtl.Register(bitwidth=32, name="query_addr")
mem_read_data = main_memory[query_addr]
page_fault <<= (state != 0) & (mem_read_data[31] == 0)

# Step 1 : Split input into the three offsets
offset1 = virtual_addr_i[22:32]
offset2 = virtual_addr_i[12:22]
offset3 = virtual_addr_i[0:12]

# Step 2 : UPDATE STATE according to state diagram in instructions

# Step 3 : Determine physical address by walking the page table structure

# Step 4 : Determine the outputs based on the last level of the page table walk

with pyrtl.conditional_assignment:

    with state == 0:
        physical_addr_o |= 0
        dirty_o |= 0
        valid_o |= 0
        ref_o |= 0
        error_code_o |= 0
        finished_walk_o |= 0

        with reset_i:
            state.next |= 0
        with pyrtl.otherwise:
            with new_req_i:
                state.next |= 1
                query_addr.next |= pyrtl.concat(base_register, offset1)
            with pyrtl.otherwise:
                state.next |= 0

    with state == 1:
        with reset_i:
            physical_addr_o |= 0
            dirty_o |= 0
            valid_o |= 0
            ref_o |= 0
            error_code_o |= 0
            finished_walk_o |= 0
            state.next |= 0
        with pyrtl.otherwise:
            physical_addr_o |= 0
            dirty_o |= mem_read_data[30]
            valid_o |= mem_read_data[31]
            ref_o   |= mem_read_data[29]

            with page_fault:
                error_code_o |= 1
                finished_walk_o |= 1
                state.next |= 0
            with pyrtl.otherwise:
                error_code_o |= 0
                finished_walk_o |= 0
                state.next |= 2
                query_addr.next |= pyrtl.concat(mem_read_data[0:22], offset2)

    with state == 2:
        with reset_i:
            physical_addr_o |= 0
            dirty_o |= 0
            valid_o |= 0
            ref_o |= 0
            error_code_o |= 0
            finished_walk_o |= 0
            state.next |= 0
        with pyrtl.otherwise:
            dirty_o |= mem_read_data[30]
            valid_o |= mem_read_data[31]
            ref_o   |= mem_read_data[29]
            finished_walk_o |= 1
            state.next |= 0
            query_addr.next |= query_addr

            with page_fault:
                error_code_o |= 1
                physical_addr_o |= 0

            with pyrtl.otherwise:
                with (req_type_i == 1) & (mem_read_data[28] == 0):
                    error_code_o |= 2
                    physical_addr_o |= 0

                with (req_type_i == 0) & (mem_read_data[27] == 0):
                    error_code_o |= 4
                    physical_addr_o |= 0

                with pyrtl.otherwise:
                    error_code_o |= 0
                    physical_addr_o |= pyrtl.concat(mem_read_data[0:20], offset3)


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

    def run_walk(mem, req_type=0, reset_cycle=-1):
        tr = pyrtl.SimulationTrace()
        sim = pyrtl.Simulation(tracer=tr, memory_value_map={main_memory: mem})
        for i in range(3):
            sim.step({
                new_req_i: 1 if i == 0 else 0,
                reset_i: 1 if i == reset_cycle else 0,
                virtual_addr_i: 0xD0388DB3,
                req_type_i: req_type
            })
        return tr

    # Basic walk
    sim_trace = run_walk(memory, req_type=0)
    sim_trace.render_trace(symbol_len=20)
    assert sim_trace.trace["physical_addr_o"][-1] == 0x61D26DB3
    assert sim_trace.trace["error_code_o"][-1] == 0

    # Page fault (error 001)
    mem_pf = dict(memory)
    mem_pf[4293918528] = memory[4293918528] & 0x7FFFFFFF  # clear valid bit in first-level PTE
    tr_pf = run_walk(mem_pf, req_type=0)
    assert tr_pf.trace["error_code_o"][1] == 1
    assert tr_pf.trace["finished_walk_o"][1] == 1

    # Readability (error 100)
    mem_read = dict(memory)
    mem_read[4294029192] = memory[4294029192] & ~(1 << 27)  # clear readable bit
    tr_read = run_walk(mem_read, req_type=0)
    assert tr_read.trace["error_code_o"][-1] == 4

    # Writability (error 010)
    tr_write = run_walk(memory, req_type=1)
    assert tr_write.trace["error_code_o"][-1] == 2

    # Reset behavior (all outputs 0 when reset is active)
    tr_reset = run_walk(memory, req_type=0, reset_cycle=1)
    assert tr_reset.trace["physical_addr_o"][1] == 0
    assert tr_reset.trace["error_code_o"][1] == 0
    assert tr_reset.trace["finished_walk_o"][1] == 0
    assert tr_reset.trace["dirty_o"][1] == 0
    assert tr_reset.trace["valid_o"][1] == 0
    assert tr_reset.trace["ref_o"][1] == 0
