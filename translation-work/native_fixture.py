"""Synthetic, valid native package used by tests and read-only doctor."""

import struct

from odd_town import PACKAGE_MAGIC, write_string


def fixture():
    key = b"A733131749DBE9FEAF30DCADB321D638"
    ns = b"\x00\x01\x00\x00\x00\x00\x21\x00\x00\x00"
    first = b"prefix" + ns + key + b"\0" + write_string("Options") + b"suffix"
    second = b"unrelated"
    header = bytearray(240)
    header[:4] = PACKAGE_MAGIC
    struct.pack_into("<qq", header, 24, len(first), len(header))
    struct.pack_into("<qq", header, 120, len(second), len(header) + len(first))
    return bytes(header), first + second + PACKAGE_MAGIC
