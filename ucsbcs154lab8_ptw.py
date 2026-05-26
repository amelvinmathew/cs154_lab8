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

with state == 0:
    physical_addr_o |= 0
    dirty_o |= 0
    valid_o |= 0
    ref_o |= 0
    error_code_o |= 0
    finished_walk_o |= 0
    
    with new_req_i:
        state.next |= 1
        query_addr.next |= pyrtl.concat(base_register, offset1)

with state == 1:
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
    physical_addr_o |= 0
    dirty_o |= 0
    valid_o |= 0
    ref_o |= 0
    error_code_o |= 0
    finished_walk_o |= 1
    state.next |= 0
    query_addr.next |= query_addr
    
    with page_fault:
        error_code_o |= 1
    with pyrtl.otherwise:
        with (req_type_i == 1) & (mem_read_data[28] == 0):
            error_code_o |= 2
        with pyrtl.otherwise:
            with (req_type_i == 0) & (mem_read_data[27] == 0):
                error_code_o |= 4
            with pyrtl.otherwise:
                error_code_o |= 0
                physical_addr_o |= pyrtl.concat(mem_read_data[0:20], offset3)

def testComprehensivePTW(self):
    sim_trace = pyrtl.SimulationTrace()
    sim = pyrtl.Simulation(tracer=sim_trace)

    def step(new_req, addr, req_type, mem_data):
        sim.step({
            new_req_i: new_req,
            virt_addr_i: addr,
            req_type_i: req_type,
            mem_read_data: mem_data
        })

    step(1, 0x12345678, 0, 0)
    step(0, 0, 0, 0b111 << 29 | 0xABCDE)
    step(0, 0, 0, (1 << 31) | (1 << 27) | (1 << 28) | 0x12345)

    assert sim.inspect(finished_walk_o) == 1
    assert sim.inspect(error_code_o) == 0

    sim = pyrtl.Simulation(tracer=sim_trace)

    step(1, 0x11111111, 0, 0)
    step(0, 0, 0, (1 << 31) | 0xAAAAA)
    step(0, 0, 0, (1 << 31) | (1 << 28) | 0xBBBBB)

    assert sim.inspect(error_code_o) == 4

    sim = pyrtl.Simulation(tracer=sim_trace)

    step(1, 0x22222222, 1, 0)
    step(0, 0, 1, (1 << 31) | 0xAAAAA)
    step(0, 0, 1, (1 << 31) | (1 << 27) | 0xBBBBB)

    assert sim.inspect(error_code_o) == 2

    sim = pyrtl.Simulation(tracer=sim_trace)

    step(1, 0x33333333, 0, 0)
    step(1, 0x99999999, 0, (1 << 31) | 0xAAAAA)
    step(0, 0, 0, (1 << 31) | (1 << 27) | (1 << 28) | 0xBBBBB)

    assert sim.inspect(finished_walk_o) == 1
    assert sim.inspect(error_code_o) == 0

    sim = pyrtl.Simulation(tracer=sim_trace)

    step(1, 0x44444444, 0, 0)
    step(0, 0, 0, (1 << 31) | (1 << 30) | (1 << 29) | 0xAAAAA)

    assert sim.inspect(valid_o) == 1
    assert sim.inspect(dirty_o) == 1
    assert sim.inspect(ref_o) == 1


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

    testComprehensivePTW()
