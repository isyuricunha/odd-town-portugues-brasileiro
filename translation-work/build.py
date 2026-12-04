"""Complete native build and lightweight publication verification."""

from collections import defaultdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from pak_v11 import pack_files, verify_archive

from catalog import PATCH
from odd_town import rebuild, scan
from sources import DEPLOYMENT, repak
import transactions as txn
from workspace import canonical_json, fingerprint

BUILD = "translation-work/build-manifest.json"


def candidate_receipt(manifest, records):
    if not records or any(not record["PTBR"] for record in records):
        pending = sum(not record["PTBR"] for record in records)
        raise ValueError(f"build exige tradução completa: {pending} entradas pendentes")
    if manifest["deployment"] != DEPLOYMENT:
        raise ValueError("destino de instalação incompatível")
    return {"schema": 1, "complete": True, "record_count": len(records),
            "catalog_sha256": manifest["catalog_sha256"],
            "translation_sha256": fingerprint(records), "sources": manifest["sources"],
            "source_build": manifest["source_build"], "deployment": DEPLOYMENT}


def output_files(root):
    tree = txn.safe_path(root, "PTBR")
    found = set()
    if tree.exists() and not tree.is_dir():
        raise ValueError("PTBR deve ser um diretório")
    for path in tree.rglob("*"):
        name = path.relative_to(tree).as_posix()
        txn.safe_path(tree, name)
        if path.is_file():
            found.add(name)
    return found


def build(root, executable, load, check_sources):
    with txn.lock(root):
        txn.finish_completed(root)
        manifest, records, _, observed = load(root)
        receipt = candidate_receipt(manifest, records)
        check_sources(root, manifest)
        unexpected = output_files(root) - {PATCH}
        if unexpected:
            raise ValueError(f"arquivos inesperados em PTBR: {sorted(unexpected)}")
        grouped = defaultdict(list)
        for record in records:
            grouped[(record["header_file"], record["source_file"])].append(record)
        with TemporaryDirectory(prefix="odd-town-build-") as directory:
            temp = Path(directory)
            expected = {}
            contents = {}
            for names, rows in grouped.items():
                raw = tuple(txn.read(txn.managed(root, f"EN/{name}")) for name in names)
                for name, data in zip(names, raw):
                    observed[f"EN/{name}"] = manifest["sources"][name]
                    if txn.digest(data) != manifest["sources"][name]:
                        raise ValueError(f"fonte alterada durante build: {name}")
                native = {unit.key: unit.source for unit in scan(*raw)}
                if native != {row["key"]: row["EN"] for row in rows}:
                    raise ValueError(f"catálogo não corresponde ao pacote: {names[1]}")
                localized = rebuild(*raw, {row["key"]: row["PTBR"] for row in rows})
                if localized == raw:
                    continue
                for name, data in zip(names, localized):
                    expected[name] = txn.digest(data)
                    contents[name] = data
            if not expected:
                raise ValueError("nenhum pacote nativo foi alterado")
            data = pack_files(contents)
            verify_archive(data, contents)
            if executable is not None:
                out = temp / "patch.pak"
                out.write_bytes(data)
                if set(repak(executable, "list", out).splitlines()) != expected.keys():
                    raise ValueError("inventário interno do pacote diverge")
                repak(executable, "unpack", "-q", "-o", temp / "check", out)
                for name, checksum in expected.items():
                    if txn.digest(txn.read(txn.safe_path(temp / "check", name))) != checksum:
                        raise ValueError(f"arquivo alterado no round-trip do pacote: {name}")
        receipt["output"] = {PATCH: txn.digest(data)}
        txn.commit(root, {f"PTBR/{PATCH}": data, BUILD: canonical_json(receipt)},
                   observed=observed)
        return receipt


def verify(root, load, check_sources):
    manifest, records, _, _ = load(root)
    expected = candidate_receipt(manifest, records)
    check_sources(root, manifest)
    metadata = txn.read(txn.managed(root, BUILD))
    if metadata is None:
        raise ValueError("manifesto de build ausente; execute build")
    actual = json.loads(metadata)
    output = actual.pop("output", {})
    if expected != actual:
        raise ValueError("build desatualizada ou manifesto inválido; execute build")
    if output.keys() != {PATCH} or output_files(root) != {PATCH}:
        raise ValueError("inventário do PTBR não corresponde ao pacote esperado")
    data = txn.read(txn.managed(root, f"PTBR/{PATCH}"))
    if not data or txn.digest(data) != output[PATCH]:
        raise ValueError(f"checksum do pacote não corresponde: {PATCH}")
    txn.refuse_pending(root)
    return {**expected, "output": output}
