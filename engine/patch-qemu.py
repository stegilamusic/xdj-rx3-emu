#!/usr/bin/env python3
"""patch-qemu.py - puts qemu-fast.c inside Ubuntu's qemu-arm-static for x86-64.

  patch-qemu.py <qemu-arm-static> <qemu-fast.o> <output>

The new functions go in the room left in the last page of qemu's code, which is empty and is loaded with the rest: the file keeps its size and its
structure. The first two instructions of each function they stand in for become a jump to them; those two, with a jump back, are the way to the
original. It works on one binary only, checked by SHA-256: with another one the addresses would mean nothing, so it stops without writing."""
import hashlib
import struct
import sys

SHA256 = "3e9b54467ec0bce360fc7faa11ab8fc40fa99c2fc6be3e6a1cc6bf5502d4a636"      # qemu-user-static 1:8.2.2+ds-0ubuntu1.20, amd64
ROOM, END = 0x2c06f0, 0x2c1000                              # after the code, up to the end of the page
ENTRY = bytes.fromhex("f30f1efa55")                         # endbr64; push %rbp: how all of these begin
FUNCTIONS = {                                               # helper_...
    "add": 0x0eae10,                                        # gvec_fadd_s
    "sub": 0x0edd30,                                        # gvec_fsub_s
    "mul": 0x0ee9d0,                                        # gvec_fmul_s
    "max": 0x0eff20,                                        # gvec_fmax_s
    "min": 0x0f0140,                                        # gvec_fmin_s
    "cpsr_write": 0x0ea190,                                 # cpsr_write
    "lookup": 0x1052d0,                                     # lookup_tb_ptr
}
VARIABLES = {"qemu_loglevel": 0x40cd64, "qemu_one_insn": 0x40d0b8}


def jump(at, to):
    return b"\xe9" + struct.pack("<i", to - (at + 5))


def link(obj, base, known):
    """The code and constants of an object file, placed at `base`, and the addresses of its functions. Only what a small program without data can
    hold; the constants that appear more than once are written once, as a linker does: there is little room."""
    table, = struct.unpack_from("<Q", obj, 40)
    count, = struct.unpack_from("<H", obj, 60)
    head = [struct.unpack_from("<IIQQQQIIQQ", obj, table + 64 * i) for i in range(count)]
    names = head[struct.unpack_from("<H", obj, 62)[0]][4]
    text = lambda at: obj[at:obj.index(b"\0", at)].decode()
    out, where, shared = bytearray(), {}, {}                # section: the address of each of its pieces, and their size
    for i, (name, kind, flags, _, at, size, _, _, align, entry) in enumerate(head):
        name = text(names + name)
        if not flags & 2 or not size or name.startswith((".eh_frame", ".note")):                  # not loaded, or of no use here
            continue
        if kind != 1 or flags & 1:
            sys.exit(f"qemu-fast.o: {name} is data that can be written: there is no room for it")
        piece = entry if flags & 0x10 and not flags & 0x20 and entry else size                    # constants, but not strings
        where[i] = piece, []
        for at in range(at, at + size, piece):
            data = obj[at:at + piece]
            if data not in shared:
                out += b"\xcc" * (-(base + len(out)) % align)
                shared[data] = base + len(out)
                out += data
            where[i][1].append(shared[data])
    symbols = next(h for h in head if h[1] == 2)
    strings = head[symbols[6]][4]
    address, found = [], {}
    for at in range(symbols[4], symbols[4] + symbols[5], 24):
        name, info, _, section, value, _ = struct.unpack_from("<IBBHQQ", obj, at)
        name, place = text(strings + name), known.get(text(strings + name)) if section == 0 else None
        if section in where:
            piece, pieces = where[section]
            if info & 15 != 3 or len(pieces) == 1:          # the symbol of a whole section would not say which piece
                place = pieces[value // piece] + value % piece
        address.append(place)
        if name and place is not None:
            found[name] = place
    for _, kind, _, _, at, size, _, target, _, _ in head:
        if kind != 4 or target not in where:
            continue
        for r in range(at, at + size, 24):
            offset, info, add = struct.unpack_from("<QQq", obj, r)
            if info & 0xffffffff not in (2, 4) or address[info >> 32] is None:                    # PC32, PLT32
                sys.exit(f"qemu-fast.o: relocation {info & 0xffffffff} at {offset:#x} is not one that can be done here")
            place = where[target][1][0] + offset
            struct.pack_into("<i", out, place - base, address[info >> 32] + add - place)
    return out, found


def main(stock, obj, output):
    with open(stock, "rb") as f:
        qemu = bytearray(f.read())
    if hashlib.sha256(qemu).hexdigest() != SHA256:
        sys.exit(f"{stock} is not the qemu-arm-static that this was written for")
    code, known = bytearray(), dict(VARIABLES)
    for name, at in FUNCTIONS.items():                      # the ways to the originals
        assert qemu[at:at + 5] == ENTRY
        known["qemu_" + name] = ROOM + len(code)
        code += ENTRY + jump(ROOM + len(code) + 5, at + 5)
    code += b"\xcc" * (-(ROOM + len(code)) % 16)
    with open(obj, "rb") as f:
        fast, found = link(f.read(), ROOM + len(code), known)
    code += fast
    if ROOM + len(code) > END:
        sys.exit(f"{len(code)} bytes of code: there is room for {END - ROOM}")
    assert not any(qemu[ROOM:END])
    qemu[ROOM:ROOM + len(code)] = code
    for name, at in FUNCTIONS.items():
        qemu[at:at + 5] = jump(at, found["fast_" + name])
    start, = struct.unpack_from("<Q", qemu, 32)             # the segment of the code goes on to the end of the page
    for at in range(start, start + 56 * struct.unpack_from("<H", qemu, 56)[0], 56):
        kind, flags, offset, address, _, size = struct.unpack_from("<IIQQQQ", qemu, at)
        if kind == 1 and flags & 1:
            assert offset == address and offset + size <= ROOM
            struct.pack_into("<QQ", qemu, at + 32, END - offset, END - offset)
    with open(output, "wb") as f:
        f.write(qemu)
    print(f"{output}: {len(code)} bytes of code for {len(FUNCTIONS)} functions, room for {END - ROOM}")


main(*sys.argv[1:])
