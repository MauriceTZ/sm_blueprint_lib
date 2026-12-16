from typing import Sequence
from numpy import ndarray, array

from ..constants import TICKS_PER_SECOND
from ..blueprint import Blueprint
from ..parts import LogicGate, Timer
from ..pos import *
from ..prebuilds.adder import simple_adder_subtractor
from ..prebuilds.register import shift_register, register
from ..prebuilds.decoder import decoder
from ..utils import connect, get_bits_required


def ALU(bp: Blueprint,
        bit_length: int,
        pos: Pos | Sequence = (0, 0, 0)):
    pos = check_pos(pos)
    NUM_FLAGS = 5  # Zero, Negative/Sign, Carry, Overflow, Divide by Zero
    ZERO = 0
    SIGN = 1
    CARRY = 2
    OVERFLOW = 3
    DIVZERO = 4
    NUM_OPERATIONS = 9
    # 0: Addition A + B
    # 1: Subtraction A - B
    # 2: Multiplication A * B
    # 3: Division A / B
    # 4: AND A & B
    # 5: OR A | B
    # 6: XOR A ^ B
    # 7: NOT ~A
    # 8: NOT ~B
    ADDITION = 0
    SUBTRACTION = 1
    MULTIPLICATION = 2
    DIVISION = 3
    AND = 4
    OR = 5
    XOR = 6
    NOT_A = 7
    NOT_B = 8

    # Input registers
    # Operand A
    reg_a = shift_register(
        bp, bit_length=bit_length, OE=False, pos=pos + (0, 0, 0))

    # Operand B
    reg_b = shift_register(
        bp, bit_length=bit_length, OE=False, pos=pos + (bit_length + 1, 0, 0))

    # Operation selector register
    reg_op = register(
        bp, bit_length=get_bits_required(NUM_OPERATIONS), OE=False, pos=pos + (bit_length * 2 + 2, 0, 0))

    # operation decoder
    op_decoder = decoder(bp, num_address=NUM_OPERATIONS,
                         pos=pos + (bit_length * 2 + 2, -3, 0))

    # Enable/Execute line for the ALU operations
    execute_line = LogicGate(pos + ((bit_length + 1) * 2 +
                             get_bits_required(NUM_OPERATIONS) + 1, 1, 0), "FF0000", 1)
    timer_delay_exec = Timer(pos + ((bit_length + 1) * 2 + get_bits_required(
        NUM_OPERATIONS) + 1, 0, 0), "000000", divmod(1, TICKS_PER_SECOND))

    # Internal bus to move stuff around
    bus = [LogicGate(pos + (x, -3, 0), "FF0000", 1) for x in range(bit_length)]

    # adder for basic addition and subtraction
    simple_adder = simple_adder_subtractor(
        bp, bit_length=bit_length, pos=pos + (0, -10, 0))
    simple_adder_reg_a = register(
        bp, bit_length=bit_length, OE=False, pos=pos + (0, -7, 2))
    simple_adder_reg_b = register(
        bp, bit_length=bit_length, OE=False, pos=pos + (0, -7, 0))

    # Sign registers
    reg_sign_a = register(
        bp, bit_length=1, OE=False, pos=pos + (bit_length + 1, -10, 0))
    reg_sign_b = register(
        bp, bit_length=1, OE=False, pos=pos + (bit_length + 3, -10, 0))

    # Add or Sub register selector for the adder
    reg_add_sub_selector = register(
        bp, bit_length=1, OE=False, pos=pos + (bit_length + 5, -10, 0))

    # Adder for multiplication and division
    adder_mul_div = simple_adder_subtractor(
        bp, bit_length=bit_length * 2, pos=pos + (0, -20, 0))
    adder_mul_div_reg_a = shift_register(
        bp, bit_length=bit_length * 2, OE=False, pos=pos + (0, -17, 2))
    adder_mul_div_reg_b = shift_register(
        bp, bit_length=bit_length * 2, OE=False, pos=pos + (0, -17, 0))

    # Bitwise operation array compute selector
    bitwise_arr = array([[[LogicGate(pos + (x + 1, -27, y), "0000FF", 0),
                           LogicGate(pos + (x + 1, -26, y), "FF0000", y)]
                          for y in range(3)]
                         for x in range(bit_length)], dtype=object)
    print(bitwise_arr.shape)
    bitwise_outputs = [LogicGate(pos + (x + 1, -28, 0), "0000FF", 1)
                       for x in range(bit_length)]

    bitwise_zero = LogicGate(pos + (bit_length + 1, -28, 0), "0000FF", 4)
    bitwise_or_ops = LogicGate(op_decoder[1][OR].pos + (0, -3, 0), "000000", 1)
    bitwise_flag_ops_enb = LogicGate(
        op_decoder[1][OR].pos + (0, -4, 0), "000000", 0)

    connect(bitwise_or_ops, bitwise_flag_ops_enb)
    connect(bitwise_zero, bitwise_flag_ops_enb)

    # Output registers (results may require two registers)
    reg_r0 = register(
        bp, bit_length=bit_length, OE=True, pos=pos + (0, -35, 0))
    reg_r1 = register(
        bp, bit_length=bit_length, OE=True, pos=pos + (bit_length + 1, -35, 0))

    # Flags register
    reg_flags = register(
        bp, bit_length=NUM_FLAGS, OE=True, pos=pos + ((bit_length + 1) * 2, -35, 0))

    # Execution complete/Done line
    exec_complete = LogicGate(
        pos + ((bit_length + 1) * 2 + NUM_FLAGS + 1, -35, 0), "0000FF", 1)

    # Op register to op decoder
    connect(reg_op[0][:, 0], op_decoder[0])

    # Connect bitwise logic
    connect(reg_a[0][0][:, 0], bitwise_arr[:, :, 1])
    connect(reg_b[0][0][:, 0], bitwise_arr[:, :, 1])
    connect(bitwise_arr[:, :, 1], bitwise_arr[:, :, 0])
    connect(bitwise_arr[:, :, 0], bitwise_outputs)
    # Op Decoder outputs to bitwise array selector
    connect(op_decoder[1][AND], bitwise_arr[:, AND-4, 0])
    connect(op_decoder[1][OR], bitwise_arr[:, OR-4, 0])
    connect(op_decoder[1][XOR], bitwise_arr[:, XOR-4, 0])
    connect(bitwise_outputs, reg_r0[0][:, 3])
    connect(bitwise_outputs, bitwise_zero)
    # Timing delay execute line to op decoder
    connect(execute_line, timer_delay_exec)
    connect(timer_delay_exec, op_decoder[2])

    # AND OR XOR
    and_t0 = Timer(op_decoder[1][AND].pos + (0, -1, 0),
                   "000000", divmod(1, TICKS_PER_SECOND))
    and_t1 = Timer(op_decoder[1][AND].pos + (0, -2, 0),
                   "000000", divmod(2, TICKS_PER_SECOND))
    or_t0 = Timer(op_decoder[1][OR].pos + (0, -1, 0),
                  "000000", divmod(1, TICKS_PER_SECOND))
    or_t1 = Timer(op_decoder[1][OR].pos + (0, -2, 0),
                  "000000", divmod(2, TICKS_PER_SECOND))
    xor_t0 = Timer(op_decoder[1][XOR].pos + (0, -1, 0),
                   "000000", divmod(1, TICKS_PER_SECOND))
    xor_t1 = Timer(op_decoder[1][XOR].pos + (0, -2, 0),
                   "000000", divmod(2, TICKS_PER_SECOND))

    connect((and_t0, or_t0, xor_t0), bitwise_or_ops)
    bitwise_flags_t0 = Timer(
        op_decoder[1][OR].pos + (1, -3, 0), "000000", divmod(0, TICKS_PER_SECOND))
    connect(bitwise_flag_ops_enb, reg_flags[0][ZERO, -1])
    connect(bitwise_or_ops, bitwise_flags_t0)
    connect(bitwise_flags_t0, reg_flags[1])

    for enc, t0, t1 in zip([AND, OR, XOR], [and_t0, or_t0, xor_t0], [and_t1, or_t1, xor_t1]):
        connect(op_decoder[1][enc], t0)
        connect(t0, t1)
        connect(t0, reg_r0[1])
        connect(t1, exec_complete)

    bp.add(bus, bitwise_arr, bitwise_outputs, bitwise_zero, bitwise_or_ops, bitwise_flag_ops_enb, bitwise_flags_t0, and_t0, and_t1, or_t0, or_t1, xor_t0, xor_t1,
           execute_line, timer_delay_exec, exec_complete)
