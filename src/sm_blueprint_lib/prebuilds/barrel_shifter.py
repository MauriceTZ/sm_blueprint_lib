from ..utils import get_bits_required, connect
from typing import Sequence
from numpy import ndarray
from ..utils import get_bits_required, connect, num_to_bit_list
from ..constants import AXIS
from ..blueprint import Blueprint
from ..parts import LogicGate
from ..pos import *


def barrel_shifter(bp: Blueprint, bit_length: int, num_bit_shift: int, pos: Pos | Sequence = (0, 0, 0), signed=True):
    pos = check_pos(pos)
    Y_offset = num_bit_shift

    if signed:
        # Calculate maximum leftward shift to prevent negative X coordinates
        X_offset = 2 ** (num_bit_shift - 1)

        inputs = [LogicGate(pos + (x + X_offset, Y_offset, 0), "FF0000", 1)
                  for x in range(bit_length)]

        inputs_shift_binary = ndarray((num_bit_shift, 2), dtype=LogicGate)
        for x in range(num_bit_shift):
            inputs_shift_binary[x, :] = [
                LogicGate(pos + (bit_length + X_offset +
                          x + 1, Y_offset, 0), "FF0000", 4),
                LogicGate(pos + (bit_length + X_offset + x +
                          1, Y_offset + 1, 0), "FF0000", 1),
            ]

        arr = [
            [
                [LogicGate(pos + (x + X_offset, Y_offset - y - 1, 0), "000000")
                 for x in range(bit_length + (2**y - 1 if y != num_bit_shift - 1 else 0))]
                for y in range(num_bit_shift)
            ],
            [
                [LogicGate(pos + ((x - (2**y if y == num_bit_shift-1 else 0)) + X_offset, Y_offset - y - 1, 1), "000000")
                 for x in range(2**y, bit_length + 2**(y+1) - 1 - (2**y if y == num_bit_shift-1 else 0))]
                for y in range(num_bit_shift)
            ],
            [
                [LogicGate(pos + (x + X_offset, Y_offset - y - 1, 2), "000000" if y != num_bit_shift - 1 else "0000FF", 1)
                 for x in range(bit_length - 1 + (2**(y+1) if y != num_bit_shift-1 else 1))]
                for y in range(num_bit_shift)
            ],
        ]

        connect(inputs, arr[0][0])
        connect(inputs, arr[1][0])

        for y in range(num_bit_shift):
            connect(arr[0][y], arr[2][y])
        for y in range(num_bit_shift-1):
            connect(arr[2][y], arr[0][y+1])
            connect(arr[1][y], arr[2][y][2**y:])
        for y in range(num_bit_shift-2):
            connect(arr[2][y], arr[1][y+1])

        connect(arr[2][-2][2**(num_bit_shift-1):], arr[1][-1])
        connect(arr[1][-1], arr[2][-1])

        for y in range(num_bit_shift):
            connect(inputs_shift_binary[y, 0], arr[0][y])
            connect(inputs_shift_binary[y, 1], arr[1][y])

        bp.add(inputs, inputs_shift_binary, arr)
        return inputs, inputs_shift_binary, arr

    else:
        # Optimized Unsigned implementation (Dynamic Topology Pruning + Aligned Outputs)
        inputs = [LogicGate(pos + (x + 1, Y_offset, 0), "FF0000", 1)
                  for x in range(bit_length)]
        inputs_shift_binary = ndarray((num_bit_shift, 2), dtype=LogicGate)

        # Max length to position control pins out of the way
        max_len = bit_length + (2**num_bit_shift) - 1
        print(f"[Barrel shift] output {max_len=}")
        for x in range(num_bit_shift):
            inputs_shift_binary[x, :] = [
                LogicGate(pos + (x + max_len + 2, Y_offset, 0), "FF0000", 4),
                LogicGate(pos + (x + max_len + 2, Y_offset + 1, 0), "FF0000", 1),
            ]

        internal_gates = []
        outputs = []
        stage_inputs = inputs

        # Build the matrix dynamically, stage by stage
        for y in range(num_bit_shift):
            shift_amount = 2**y
            next_stage_inputs = []
            is_last = (y == num_bit_shift - 1)

            # Maximum valid index from previous stage
            V_in = len(stage_inputs) - 1
            V_out = V_in + shift_amount          # Maximum valid index after this shift

            for x in range(V_out + 1):
                has_pass = x <= V_in
                has_shift = x >= shift_amount

                final_color = "0000FF" if is_last else "000000"

                if has_pass and has_shift:
                    # Both paths overlap: We need the full 3-gate MUX
                    and_p = LogicGate(
                        pos + (x + 1, Y_offset - y - 1, 0), "000000", 0)
                    and_s = LogicGate(
                        pos + (x + 1, Y_offset - y - 1, 1), "000000", 0)
                    or_g = LogicGate(
                        pos + (x + 1, Y_offset - y - 1, 2), final_color, 1)

                    connect(stage_inputs[x], and_p)
                    connect(stage_inputs[x - shift_amount], and_s)
                    connect(inputs_shift_binary[y, 0], and_p)
                    connect(inputs_shift_binary[y, 1], and_s)
                    connect([and_p, and_s], or_g)

                    internal_gates.extend([and_p, and_s])
                    if is_last:
                        outputs.append(or_g)
                    else:
                        internal_gates.append(or_g)

                    next_stage_inputs.append(or_g)

                elif has_pass:
                    # Shift path is impossible: Delete Shift AND and combine OR
                    # Align to Z=2 if is_last so the final row is perfectly flat
                    z_coord = 2 if is_last else 0
                    and_p = LogicGate(
                        pos + (x + 1, Y_offset - y - 1, z_coord), final_color, 0)
                    connect(stage_inputs[x], and_p)
                    connect(inputs_shift_binary[y, 0], and_p)

                    if is_last:
                        outputs.append(and_p)
                    else:
                        internal_gates.append(and_p)

                    next_stage_inputs.append(and_p)

                elif has_shift:
                    # Pass path is impossible: Delete Pass AND and combine OR
                    # Align to Z=2 if is_last so the final row is perfectly flat
                    z_coord = 2 if is_last else 1
                    and_s = LogicGate(
                        pos + (x + 1, Y_offset - y - 1, z_coord), final_color, 0)
                    connect(stage_inputs[x - shift_amount], and_s)
                    connect(inputs_shift_binary[y, 1], and_s)

                    if is_last:
                        outputs.append(and_s)
                    else:
                        internal_gates.append(and_s)

                    next_stage_inputs.append(and_s)

            # Move down to the next stage
            stage_inputs = next_stage_inputs

        bp.add(inputs, inputs_shift_binary, internal_gates, outputs)
        return inputs, inputs_shift_binary, internal_gates, outputs


def sprite_blitter_2d(bp: Blueprint,
                      sprite_w: int = 8, sprite_h: int = 8,
                      screen_w: int = 32, screen_h: int = 32,
                      pos: Pos | Sequence = (0, 0, 0)):
    pos = check_pos(pos)

    num_shift_x = get_bits_required(screen_w)
    num_shift_y = get_bits_required(screen_h)

    # Control pins
    x_shift_binary = ndarray((num_shift_x, 2), dtype=LogicGate)
    y_shift_binary = ndarray((num_shift_y, 2), dtype=LogicGate)
    ctrl_x_offset = screen_w + 2

    for s in range(num_shift_x):
        nor_g = LogicGate(pos + (ctrl_x_offset + s, 0, 0), "FF0000", 4)
        or_g = LogicGate(pos + (ctrl_x_offset + s, 1, 0), "FF0000", 1)
        connect(or_g, nor_g)
        x_shift_binary[s, :] = [nor_g, or_g]

    for s in range(num_shift_y):
        nor_g = LogicGate(pos + (ctrl_x_offset + s, 2, 0), "FF0000", 4)
        or_g = LogicGate(pos + (ctrl_x_offset + s, 3, 0), "FF0000", 1)
        connect(or_g, nor_g)
        y_shift_binary[s, :] = [nor_g, or_g]

    inputs = ndarray((sprite_h, sprite_w), dtype=LogicGate)
    all_gates = []

    for r in range(sprite_h):
        for c in range(sprite_w):
            gate = LogicGate(pos + (c, 0, r), "FF0000", 1)
            inputs[r, c] = gate
            all_gates.append(gate)

    all_gates.extend(x_shift_binary.flatten())
    all_gates.extend(y_shift_binary.flatten())

    # Dictionaries to collect control pin targets for Fan-out evaluation
    x_ctrl_targets = {s: {0: [], 1: []} for s in range(num_shift_x)}
    y_ctrl_targets = {s: {0: [], 1: []} for s in range(num_shift_y)}

    depth = 1

    # STAGE 1: X-Axis Shifting (Row by Row)
    current_x_stages = []
    for r in range(sprite_h):
        current_x_stages.append({c: inputs[r, c] for c in range(sprite_w)})

    for s in range(num_shift_x):
        shift_amount = 2**s
        next_x_stages = [{} for _ in range(sprite_h)]

        for r in range(sprite_h):
            stage_dict = current_x_stages[r]
            if not stage_dict:
                continue

            min_c = min(stage_dict.keys())
            max_c = max(stage_dict.keys())
            V_out_max = min(max_c + shift_amount, screen_w - 1)

            for c in range(min_c, V_out_max + 1):
                gate_pass = stage_dict.get(c)
                gate_shift = stage_dict.get(c - shift_amount)

                if gate_pass and gate_shift:
                    and_p = LogicGate(pos + (c, depth, r), "000000", 0)
                    and_s = LogicGate(pos + (c, depth + 1, r), "000000", 0)
                    or_g = LogicGate(pos + (c, depth + 2, r), "000000", 1)

                    connect(gate_pass, and_p)
                    connect(gate_shift, and_s)
                    connect([and_p, and_s], or_g)

                    x_ctrl_targets[s][0].append(and_p)
                    x_ctrl_targets[s][1].append(and_s)

                    all_gates.extend([and_p, and_s, or_g])
                    next_x_stages[r][c] = or_g

                elif gate_pass:
                    and_p = LogicGate(pos + (c, depth + 2, r), "000000", 0)
                    connect(gate_pass, and_p)
                    x_ctrl_targets[s][0].append(and_p)

                    all_gates.append(and_p)
                    next_x_stages[r][c] = and_p

                elif gate_shift:
                    and_s = LogicGate(pos + (c, depth + 2, r), "000000", 0)
                    connect(gate_shift, and_s)
                    x_ctrl_targets[s][1].append(and_s)

                    all_gates.append(and_s)
                    next_x_stages[r][c] = and_s

        depth += 3
        current_x_stages = next_x_stages

    # Transpose for Y-Axis
    current_y_stages = [{} for _ in range(screen_w)]
    for r in range(sprite_h):
        for c, gate in current_x_stages[r].items():
            current_y_stages[c][r] = gate

    # STAGE 2: Y-Axis Shifting (Column by Column)
    for s in range(num_shift_y):
        shift_amount = 2**s
        is_last_y = (s == num_shift_y - 1)
        next_y_stages = [{} for _ in range(screen_w)]

        for c in range(screen_w):
            stage_dict = current_y_stages[c]
            if not stage_dict:
                continue

            min_r = min(stage_dict.keys())
            max_r = max(stage_dict.keys())
            V_out_max = min(max_r + shift_amount, screen_h - 1)

            for r in range(min_r, V_out_max + 1):
                gate_pass = stage_dict.get(r)
                gate_shift = stage_dict.get(r - shift_amount)
                final_color = "0000FF" if is_last_y else "000000"

                if gate_pass and gate_shift:
                    and_p = LogicGate(pos + (c, depth, r), "000000", 0)
                    and_s = LogicGate(pos + (c, depth + 1, r), "000000", 0)
                    or_g = LogicGate(pos + (c, depth + 2, r), final_color, 1, xaxis=3 if is_last_y else AXIS.DEFAULT_XAXIS_INTERACTABLE, zaxis=-1 if is_last_y else AXIS.DEFAULT_ZAXIS_INTERACTABLE)

                    connect(gate_pass, and_p)
                    connect(gate_shift, and_s)
                    connect([and_p, and_s], or_g)

                    y_ctrl_targets[s][0].append(and_p)
                    y_ctrl_targets[s][1].append(and_s)

                    all_gates.extend([and_p, and_s, or_g])
                    next_y_stages[c][r] = or_g

                elif gate_pass:
                    and_p = LogicGate(pos + (c, depth + 2, r), final_color, 0, xaxis=3 if is_last_y else AXIS.DEFAULT_XAXIS_INTERACTABLE, zaxis=-1 if is_last_y else AXIS.DEFAULT_ZAXIS_INTERACTABLE)
                    connect(gate_pass, and_p)
                    y_ctrl_targets[s][0].append(and_p)

                    all_gates.append(and_p)
                    next_y_stages[c][r] = and_p

                elif gate_shift:
                    and_s = LogicGate(pos + (c, depth + 2, r), final_color, 0, xaxis=3 if is_last_y else AXIS.DEFAULT_XAXIS_INTERACTABLE, zaxis=-1 if is_last_y else AXIS.DEFAULT_ZAXIS_INTERACTABLE)
                    connect(gate_shift, and_s)
                    y_ctrl_targets[s][1].append(and_s)

                    all_gates.append(and_s)
                    next_y_stages[c][r] = and_s

        depth += 3
        current_y_stages = next_y_stages

    # --- Fan-out Evaluation & Processing ---
    def process_fan_out(ctrl_targets, shift_binary, y_coord_offset):
        for s, targets_dict in ctrl_targets.items():
            for bit, targets in targets_dict.items():
                src_gate = shift_binary[s, bit]

                if len(targets) <= 250:
                    # Safe to wire directly
                    for t in targets:
                        connect(src_gate, t)
                else:
                    # 255 limit exceeded: Generate Buffer Tree
                    chunks = [targets[i:i + 250]
                              for i in range(0, len(targets), 250)]
                    for i, chunk in enumerate(chunks):
                        # Stack intermediate gates on the Z axis directly above the original control pin
                        inter_gate = LogicGate(
                            pos + (ctrl_x_offset + s, y_coord_offset + bit, i + 1), "FF0000", 1)
                        connect(src_gate, inter_gate)
                        for t in chunk:
                            connect(inter_gate, t)
                        all_gates.append(inter_gate)

    # Process X controls (Y-offset 0) and Y controls (Y-offset 2)
    process_fan_out(x_ctrl_targets, x_shift_binary, 0)
    process_fan_out(y_ctrl_targets, y_shift_binary, 2)

    final_outputs = ndarray((screen_h, screen_w), dtype=object)
    for c in range(screen_w):
        for r, gate in current_y_stages[c].items():
            final_outputs[r, c] = gate

    bp.add(all_gates)
    return inputs, x_shift_binary, y_shift_binary, final_outputs
