# Copyright 2025 ETH Zurich and University of Bologna.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
#
# Authors:
# - Michael Rogenmoser <michaero@iis.ee.ethz.ch>
# - Tim Fischer <fischeti@iis.ee.ethz.ch>


from itertools import pairwise
from typing import Any

from systemrdl.node import AddrmapNode, FieldNode, MemNode, RegfileNode, RegNode
from systemrdl.rdltypes import AccessType


def get_layout(
    top_node: AddrmapNode,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Return hierarchical layout (blocks, registers, and memories)."""
    blocks: list[dict[str, Any]] = []
    registers: list[dict[str, Any]] = []
    memories: list[dict[str, Any]] = []
    _collect_node(top_node, [], [], blocks, registers, memories)
    return blocks, registers, memories


def _collect_node(
    node, name: list[str], array_info: list[dict[str, int]], blocks, registers, memories
):

    match node:
        case FieldNode():
            # Fields do not contribute to layout at the moment
            return

        case RegNode():
            registers.append(
                {
                    "name": name + [node.inst_name],
                    "addr": node.raw_absolute_address,
                    "offset": node.raw_address_offset,
                    "array_info": array_info + _build_array_info(node),
                }
            )
            return

        case AddrmapNode() | RegfileNode() | MemNode():
            block = {
                "name": name + [node.inst_name],
                "addr": node.raw_absolute_address,
                "size": node.size,
                "array_info": array_info + _build_array_info(node),
            }
            if node.is_array:
                block["stride"] = node.array_stride
                block["total_size"] = node.total_size
            blocks.append(block)
            if isinstance(node, MemNode):
                memory = dict(block)
                memory["ld_attrs"] = _build_memory_ld_attrs(node)
                memories.append(memory)

    match node:
        case AddrmapNode() | RegfileNode():
            # `addrmap` and `regfile` can have children, which are handled recursively
            for child in node.children():
                _collect_node(
                    child,
                    name + [node.inst_name],
                    array_info + _build_array_info(node),
                    blocks,
                    registers,
                    memories,
                )


def _build_array_info(node):
    """Build array info dict for a node if it is an array."""
    if not node.is_array:
        return []
    return [
        {
            "base": node.raw_absolute_address,
            "idx_name": node.inst_name,
            "dim": node.array_dimensions,
            "stride": node.array_stride,
        }
    ]


def _build_memory_ld_attrs(node: MemNode) -> str:
    """Build GNU ld memory-region attribute string from memory access properties."""
    attrs = []

    sw = node.get_property("sw")
    if sw in (AccessType.r, AccessType.rw, AccessType.rw1):
        attrs.append("r")
    if sw in (AccessType.w, AccessType.rw, AccessType.w1, AccessType.rw1):
        attrs.append("w")

    try:
        if node.get_property("executable"):
            attrs.append("x")
    except LookupError:
        pass

    return "".join(attrs)


def get_reg_types(
    top_node: AddrmapNode, enums: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Collect the unique register types and their bit layout.

    Types are named after their lexical RDL scope (as PeakRDL-cheader's default
    ``lexical`` type style does), so a register type used in several places is
    emitted once. If two registers share a lexical name but differ in layout or
    reset value (e.g. because of dynamic property assignments), or if no scope
    information is available, the register's hierarchical path is used instead.
    """
    enum_widths = {enum["name"]: enum["width"] for enum in enums}
    reg_types: dict[str, dict[str, Any]] = {}

    for node in top_node.descendants(unroll=False):
        if not isinstance(node, RegNode):
            continue

        reg_type = _build_reg_type(node, enum_widths)
        hier_name = node.get_path(
            hier_separator="__", array_suffix="", empty_array_suffix=""
        )
        for name in (node.get_global_type_name("__"), hier_name):
            if name is None:
                continue
            if name not in reg_types:
                reg_type["name"] = name
                reg_types[name] = reg_type
                break
            if _same_reg_layout(reg_types[name], reg_type):
                break

    return list(reg_types.values())


def _build_reg_type(node: RegNode, enum_widths: dict[str, int]) -> dict[str, Any]:
    """Build the bit layout of a register."""
    width = node.size * 8
    fields: list[dict[str, Any]] = []
    for field in sorted(node.fields(), key=lambda f: f.low):
        field_reset = field.get_property("reset")
        if not isinstance(field_reset, int):
            # Unset, or driven by a signal or another field
            field_reset = None
        encode = field.get_property("encode")
        encode_name = encode.type_name if encode is not None else None
        fields.append(
            {
                "name": field.inst_name,
                "lsb": field.low,
                "msb": field.high,
                "width": field.width,
                "reset": field_reset,
                "sw_readable": field.is_sw_readable,
                "sw_writable": field.is_sw_writable,
                "encode": encode_name,
                # Only use the enum type if it has the same width as the field
                "enum": encode_name
                if enum_widths.get(encode_name) == field.width
                else None,
                "reserved": False,
            }
        )

    # SystemRDL allows a read-only and a write-only field to share bits. Such a
    # register cannot be a single struct, so it gets a read and a write view.
    overlapping = any(a["msb"] >= b["lsb"] for a, b in pairwise(fields))
    if overlapping:
        members = None
        views = {
            "r": _build_members([f for f in fields if f["sw_readable"]], width),
            "w": _build_members([f for f in fields if f["sw_writable"]], width),
        }
        # Reset value as read back from the register
        reset_fields = [f for f in fields if f["sw_readable"]]
    else:
        members = _build_members(fields, width)
        views = {}
        reset_fields = fields

    reset = 0
    for field in reset_fields:
        if field["reset"] is not None:
            reset |= field["reset"] << field["lsb"]

    return {
        "width": width,
        "fields": fields,
        "members": members,
        "views": views,
        "reset": reset,
    }


def _build_members(fields: list[dict[str, Any]], width: int) -> list[dict[str, Any]]:
    """Build the members of a packed struct in declaration order (MSB first),
    with reserved members filling the gaps between fields."""
    members: list[dict[str, Any]] = []
    next_lsb = 0
    for field in fields:
        if field["lsb"] > next_lsb:
            members.append(_reserved_member(field["lsb"] - 1, next_lsb))
        members.append(field)
        next_lsb = field["msb"] + 1
    if next_lsb < width:
        members.append(_reserved_member(width - 1, next_lsb))
    members.reverse()
    return members


def _reserved_member(msb: int, lsb: int) -> dict[str, Any]:
    return {
        "name": f"rsvd_{msb}_{lsb}",
        "lsb": lsb,
        "msb": msb,
        "width": msb - lsb + 1,
        "reset": None,
        "sw_readable": False,
        "sw_writable": False,
        "encode": None,
        "enum": None,
        "reserved": True,
    }


def _same_reg_layout(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return (a["width"], a["fields"], a["reset"]) == (
        b["width"],
        b["fields"],
        b["reset"],
    )


def get_enums(top_node: AddrmapNode):
    """Recursively get all enums in the addrmap tree."""

    # Collect unique enums; width is the widest field the enum encodes
    seen_enums: dict[str, dict[str, Any]] = {}
    for node in top_node.descendants():
        if isinstance(node, FieldNode):
            enum = node.get_property("encode")
            if enum is None:
                continue

            if enum.type_name in seen_enums:
                seen = seen_enums[enum.type_name]
                seen["width"] = max(seen["width"], node.width)
                continue

            choices = []
            for enum_member in enum:
                choices.append(
                    {
                        "name": enum_member.name.upper(),
                        "value": enum_member.value,
                        "desc": enum_member.rdl_desc,
                    }
                )

            seen_enums[enum.type_name] = {
                "name": enum.type_name,
                "width": node.width,
                "choices": choices,
            }

    return list(seen_enums.values())
