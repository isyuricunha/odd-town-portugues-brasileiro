"""Cooked Odd Town package primitives for verified FText exports."""

from dataclasses import dataclass
import re
import struct

EXPORT_STRIDE = 96
PACKAGE_MAGIC = bytes.fromhex("c1832a9e")
BASE_TEXT = re.compile(
    rb"\x00(?P<namespace>\x01\x00\x00\x00\x00)"
    rb"\x21\x00\x00\x00(?P<key>[0-9A-F]{32})\x00"
)


@dataclass(frozen=True)
class Export:
    header: int
    start: int
    size: int


@dataclass(frozen=True)
class Unit:
    key: str
    source: str
    start: int
    end: int
    export: Export


def export_map(header: bytes, payload: bytes) -> list[Export]:
    """Recognize a contiguous serialized export map using both package boundaries."""
    if not header.startswith(PACKAGE_MAGIC) or not payload.endswith(PACKAGE_MAGIC):
        raise ValueError("assinatura de pacote incompatível")
    first_offset = struct.pack("<q", len(header))
    end = len(payload) - len(PACKAGE_MAGIC)
    maps = []
    offset = header.find(first_offset)
    while offset >= 0:
        entry = offset - 8
        position = 0
        exports = []
        while 0 <= entry <= len(header) - 16 and position < end:
            size, address = struct.unpack_from("<qq", header, entry)
            if address != len(header) + position or not 0 < size <= end - position:
                break
            exports.append(Export(entry, position, size))
            position += size
            entry += EXPORT_STRIDE
        if position == end and exports:
            maps.append(exports)
        offset = header.find(first_offset, offset + 1)
    if len(maps) != 1:
        raise ValueError("mapa de exports ausente ou ambíguo")
    return maps[0]


def read_string(data: bytes, start: int, limit: int) -> tuple[str, int]:
    if start + 4 > limit:
        raise ValueError("FString sem comprimento")
    count = struct.unpack_from("<i", data, start)[0]
    if count == 0:
        return "", start + 4
    width = 2 if count < 0 else 1
    end = start + 4 + abs(count) * width
    if end > limit or data[end - width:end] != bytes(width):
        raise ValueError("FString truncada ou sem terminador")
    content = data[start + 4:end - width].decode("utf-16-le" if width == 2 else "ascii")
    if "\0" in content:
        raise ValueError("FString contém terminador interno")
    return content, end


def write_string(value: str) -> bytes:
    if "\0" in value:
        raise ValueError("texto contém caractere NUL")
    if value.isascii():
        raw = value.encode("ascii") + b"\0"
        return struct.pack("<i", len(raw)) + raw
    raw = value.encode("utf-16-le") + b"\0\0"
    return struct.pack("<i", -(len(raw) // 2)) + raw


def scan(header: bytes, payload: bytes) -> list[Unit]:
    units = []
    sources = {}
    for export in export_map(header, payload):
        limit = export.start + export.size
        for match in BASE_TEXT.finditer(payload, export.start, limit):
            value, end = read_string(payload, match.end(), limit)
            if not value:
                continue
            key = match["key"].decode("ascii")
            if sources.setdefault(key, value) != value:
                raise ValueError(f"chave de localização com fontes divergentes: {key}")
            units.append(Unit(key, value, match.end(), end, export))
    return units


def rebuild(header: bytes, payload: bytes, translations: dict[str, str]) -> tuple[bytes, bytes]:
    units = scan(header, payload)
    unknown = translations.keys() - {unit.key for unit in units}
    if unknown:
        raise ValueError(f"chaves ausentes no pacote: {sorted(unknown)}")
    updated = bytearray(header)
    sizes = {}
    chunks = []
    cursor = 0
    for unit in units:
        value = translations.get(unit.key, unit.source)
        if value == unit.source:
            continue
        replacement = write_string(value)
        chunks.extend((payload[cursor:unit.start], replacement))
        cursor = unit.end
        delta = len(replacement) - (unit.end - unit.start)
        sizes[unit.export.header] = sizes.get(unit.export.header, 0) + delta
    chunks.append(payload[cursor:])
    position = len(header)
    for export in export_map(header, payload):
        size = export.size + sizes.get(export.header, 0)
        struct.pack_into("<qq", updated, export.header, size, position)
        position += size
    result = bytes(updated), b"".join(chunks)
    actual = {unit.key: unit.source for unit in scan(*result)}
    expected = {unit.key: translations.get(unit.key, unit.source) for unit in units}
    if actual != expected:
        raise ValueError("reconstrução alterou o inventário de textos")
    return result
