"""Deterministic uncompressed, unencrypted Unreal PAK V11 writer.

Format reference: repak v0.2.3. Independently tested against its CLI.
Original Oodle packages are imported separately through repak.
"""

from collections import defaultdict
from hashlib import sha1
import struct

from odd_town import write_string

MOUNT = "../../../"
MAGIC = 0x5A6F12E1
FLAGS32 = 0xE0000000
MAX32 = (1 << 32) - 1


def path_hash(path):
    value = 0xCBF29CE484222325
    for byte in path.lower().encode("utf-16-le"):
        value = ((value ^ byte) * 0x100000001B3) & ((1 << 64) - 1)
    return value


def pack_files(files):
    if not files:
        raise ValueError("pacote vazio")
    output = bytearray()
    encoded = bytearray()
    paths = bytearray(struct.pack("<I", len(files)))
    directories = defaultdict(dict)
    seen = set()
    for name, data in sorted(files.items()):
        parts = name.split("/")
        folded = name.casefold()
        if (any(not part or part in {".", ".."} or any(char in part for char in "\\:\0")
                for part in parts) or folded in seen):
            raise ValueError(f"caminho PAK inválido ou repetido: {name}")
        seen.add(folded)
        address = len(output)
        size = len(data)
        if max(address, size) > MAX32:
            raise ValueError("pacote excede os campos V11 de 32 bits")
        index_offset = len(encoded)
        encoded.extend(struct.pack("<III", FLAGS32, address, size))
        output.extend(struct.pack("<QQQI20sBI", 0, size, size, 0, sha1(data).digest(), 0, 0))
        output.extend(data)
        paths.extend(struct.pack("<QI", path_hash(name), index_offset))
        directories["/"]
        for length in range(1, len(parts)):
            directories["/".join(parts[:length]) + "/"]
        parent = "/".join(parts[:-1]) + "/" if len(parts) > 1 else "/"
        directories[parent][parts[-1]] = index_offset
    paths.extend(bytes(4))
    tree = bytearray(struct.pack("<I", len(directories)))
    for directory, members in sorted(directories.items()):
        tree.extend(write_string(directory))
        tree.extend(struct.pack("<I", len(members)))
        for filename, offset in sorted(members.items()):
            tree.extend(write_string(filename))
            tree.extend(struct.pack("<I", offset))
    index_offset = len(output)
    index = write_string(MOUNT) + struct.pack("<IQ", len(files), 0)
    tail = struct.pack("<I", len(encoded)) + encoded + bytes(4)
    path_offset = index_offset + len(index) + 2 * struct.calcsize("<IQQ20s") + len(tail)
    index += struct.pack("<IQQ20s", 1, path_offset, len(paths), sha1(paths).digest())
    index += struct.pack("<IQQ20s", 1, path_offset + len(paths), len(tree), sha1(tree).digest())
    index += tail
    output.extend(index)
    output.extend(paths)
    output.extend(tree)
    output.extend(bytes(17))
    output.extend(struct.pack("<IIQQ20s", MAGIC, 11, index_offset, len(index), sha1(index).digest()))
    output.extend(bytes(160))
    return bytes(output)

def verify_archive(archive, files):
    """Read back the footer, both indexes and each uncompressed payload."""
    footer_size = 221
    footer_offset = len(archive) - footer_size
    if footer_offset < 0 or archive[footer_offset:footer_offset + 17] != bytes(17):
        raise ValueError("rodapé PAK inválido")
    magic, version, index_start, index_size, checksum = struct.unpack_from(
        "<IIQQ20s", archive, footer_offset + 17
    )
    index_end = index_start + index_size
    if (magic != MAGIC or version != 11 or index_end > footer_offset
            or archive[-160:] != bytes(160)):
        raise ValueError("versão, limites ou compressão PAK inválidos")
    index = archive[index_start:index_end]
    if sha1(index).digest() != checksum:
        raise ValueError("checksum do índice PAK inválido")
    from odd_town import read_string
    mount, cursor = read_string(index, 0, len(index))
    count, seed = struct.unpack_from("<IQ", index, cursor)
    cursor += 12
    if mount != MOUNT or count != len(files) or seed != 0:
        raise ValueError("metadados do índice PAK divergentes")
    sections = []
    last_end = index_end
    for _ in range(2):
        present, start, count_bytes, checksum = struct.unpack_from("<IQQ20s", index, cursor)
        cursor += struct.calcsize("<IQQ20s")
        end = start + count_bytes
        if present != 1 or start != last_end or end > footer_offset:
            raise ValueError("limites de índice secundário inválidos")
        section = archive[start:end]
        if sha1(section).digest() != checksum:
            raise ValueError("checksum de índice secundário inválido")
        sections.append(section)
        last_end = end
    length = struct.unpack_from("<I", index, cursor)[0]
    cursor += 4
    if (length != count * 12 or last_end != footer_offset
            or index[cursor + length:] != bytes(4)):
        raise ValueError("tabela de registros PAK inválida")
    encoded = index[cursor:cursor + length]
    paths, tree = sections
    if (len(paths) != 8 + 12 * count or paths[-4:] != bytes(4)
            or struct.unpack_from("<I", paths)[0] != count):
        raise ValueError("tabela de hashes de caminho inválida")
    path_offsets = dict(struct.iter_unpack("<QI", paths[4:-4]))
    n_dirs = struct.unpack_from("<I", tree)[0]
    cursor = 4
    members = {}
    for _ in range(n_dirs):
        parent, cursor = read_string(tree, cursor, len(tree))
        n_files = struct.unpack_from("<I", tree, cursor)[0]
        cursor += 4
        for _ in range(n_files):
            name, cursor = read_string(tree, cursor, len(tree))
            offset = struct.unpack_from("<I", tree, cursor)[0]
            cursor += 4
            name = parent + name if parent != "/" else name
            if name in members or path_offsets.get(path_hash(name)) != offset:
                raise ValueError("índice de diretórios diverge do índice de caminhos")
            members[name] = offset
    if cursor != len(tree) or members.keys() != files.keys():
        raise ValueError("inventário PAK divergente")
    cursor = 0
    header_size = struct.calcsize("<QQQI20sBI")
    for name, entry in sorted(members.items(), key=lambda item: item[1]):
        if entry % 12 or entry >= len(encoded):
            raise ValueError(f"registro inválido para {name}")
        flags, start, size = struct.unpack_from("<III", encoded, entry)
        if flags != FLAGS32 or start != cursor or start + header_size + size > index_start:
            raise ValueError(f"offsets inválidos para {name}")
        locator, stored, original, method, checksum, encrypted, block = struct.unpack_from(
            "<QQQI20sBI", archive, start
        )
        data = archive[start + header_size:start + header_size + size]
        if ((locator, stored, original, method, encrypted, block) != (0, size, size, 0, 0, 0)
                or data != files[name] or sha1(data).digest() != checksum):
            raise ValueError(f"conteúdo inválido para {name}")
        cursor = start + header_size + size
    if cursor != index_start:
        raise ValueError("dados finais fora do inventário PAK")
