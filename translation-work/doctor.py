"""Read-only portable runtime preflight."""

import json
import platform
import sys

from transactions import digest, safe_path
from workspace import canonical_text
from odd_town import rebuild, scan
from native_fixture import fixture
from pak_v11 import pack_files, verify_archive

WORK = "translation-work/"
SHAPES = WORK + "engine-shapes.json"
TOOLCHAIN = WORK + "toolchain.json"
SUPPORT = WORK + "runtime-support.json"


def checked_file(root, name, checksum):
    path = safe_path(root, name)
    if not path.is_file():
        raise ValueError(f"DEPENDENCY_MISSING: {name}")
    data = path.read_bytes()
    if digest(canonical_text(data)) != checksum:
        raise ValueError(f"CHECKSUM_MISMATCH: {name}")
    return data


def check_receipts(root):
    support_path = safe_path(root, SUPPORT)
    if not support_path.is_file():
        raise ValueError(f"DEPENDENCY_MISSING: {SUPPORT}")
    support = json.loads(support_path.read_bytes())
    tooling = json.loads(checked_file(root, TOOLCHAIN, support["toolchain_sha256"]))
    shapes = json.loads(checked_file(root, SHAPES, tooling["engine_shapes_sha256"]))
    if (support["schema"], tooling["schema"], shapes["schema"]) != (1, 1, 1):
        raise ValueError("RUNTIME_METADATA_INVALID: schema desconhecido")
    if shapes["pak_version"] != 11 or shapes["export_stride"] != 96:
        raise ValueError("RUNTIME_METADATA_INVALID: formato incompatível")
    for name, checksum in tooling["files"].items():
        checked_file(root, name, checksum)
    return support, shapes


def doctor(root, load, check_sources, windows_development=False):
    machine = platform.machine().lower()
    system = platform.system()
    if sys.version_info < (3, 10):
        raise ValueError("RUNTIME_MISSING: Python 3.10+ necessário")
    if windows_development:
        if system != "Windows" or machine not in {"amd64", "x86_64", "arm64", "aarch64"}:
            raise ValueError(f"UNSUPPORTED_ARCH: desenvolvimento em {system}/{machine}")
    else:
        if system != "Linux" or machine not in {"aarch64", "arm64"}:
            raise ValueError(f"UNSUPPORTED_ARCH: esperado Ubuntu ARM64, encontrado {system}/{machine}")
        from platform import freedesktop_os_release
        distro = freedesktop_os_release()
        if distro.get("ID") != "ubuntu" or distro.get("VERSION_ID") != "24.04":
            raise ValueError("UNSUPPORTED_OS: esperado Ubuntu 24.04 LTS")
    _, shapes = check_receipts(root)
    manifest, _, _, _ = load(root)
    check_sources(root, manifest)
    try:
        source = fixture()
        row, = scan(*source)
        if rebuild(*source, {}) != source:
            raise ValueError("reconstrução de referência divergiu")
        changed = rebuild(*source, {row.key: "Op\u00e7\u00f5es"})
        after, = scan(*changed)
        if after.source != "Op\u00e7\u00f5es":
            raise ValueError("Unicode não foi preservado")
        files = {"Fixture/Native.uasset": changed[0], "Fixture/Native.uexp": changed[1]}
        data = pack_files(files)
        verify_archive(data, files)
        if digest(data) != shapes["fixture_pak_sha256"]:
            raise ValueError("arquivo PAK da fixture divergiu")
    except (ValueError, UnicodeError) as error:
        raise ValueError(f"MALFORMED_FIXTURE: {error}") from error
    return {"system": system, "architecture": machine, "python": platform.python_version(),
            "native_roundtrip": "ok", "git_normalized_receipts": "ok", "source_hashes": "ok"}
