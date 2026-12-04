"""Canonical workspace serialization and stable source reconciliation."""

from collections import Counter
from hashlib import sha256
from itertools import islice
import json
import re

BATCH_NAME = re.compile(r"batch-[0-9]{4,}\.jsonl")
TOKEN = re.compile(
    r"</?[A-Za-z][^<>\r\n]*>|</>|\{[A-Za-z0-9_]+(?:[^{}\r\n]*)?\}"
    r"|%(?:[1-9]\d*\$)?[-+ #0]*\d*(?:\.\d+)?[sdif]|%%"
)


def canonical_json(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            + "\n").encode("utf-8")


def canonical_text(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def fingerprint(value) -> str:
    return sha256(canonical_json(value)).hexdigest()


def immutable(record):
    return {key: value for key, value in record.items() if key != "PTBR"}


def indexed(records):
    result = {}
    for record in records:
        identity = record["id"]
        if identity in result:
            raise ValueError(f"ID duplicado: {identity}")
        result[identity] = record
    return result


def validate_translation(record):
    source, translation = record["EN"], record["PTBR"]
    if not isinstance(translation, str):
        raise ValueError(f"PTBR deve ser uma string: {record['id']}")
    if translation == "":
        return
    if not translation.strip() or "\0" in translation:
        raise ValueError(f"PTBR contém apenas espaços ou contém NUL: {record['id']}")
    translation.encode("utf-16-le")
    old, new = TOKEN.findall(source), TOKEN.findall(translation)
    if Counter(old) != Counter(new) or [t for t in old if t.startswith("<")] != [
        t for t in new if t.startswith("<")
    ]:
        raise ValueError(f"marcadores ou tags alterados: {record['id']}")


def reconcile(previous, candidate):
    old, new = indexed(previous), indexed(candidate)
    rows = []
    changes = []
    for identity, record in new.items():
        prior = old.get(identity)
        if prior is None:
            changes.append({"change": "added", "id": identity, "new": record})
        else:
            changed = [key for key, value in immutable(record).items()
                       if key != "row" and value != prior.get(key)]
            if changed:
                changes.append({"change": "modified", "id": identity, "fields": changed,
                                "old": prior, "new": record})
            else:
                record = {**record, "PTBR": prior["PTBR"]}
                if record["row"] != prior["row"]:
                    changes.append({"change": "moved", "id": identity,
                                    "old_row": prior["row"], "new_row": record["row"]})
        rows.append(record)
    for identity in old.keys() - new.keys():
        changes.append({"change": "removed", "id": identity, "old": old[identity]})
    return rows, sorted(changes, key=lambda change: (change["change"], change["id"]))


def batches(records, size):
    if not 1 <= size <= 10000:
        raise ValueError("o tamanho de lote deve estar entre 1 e 10000")
    return {
        f"batch-{index // size + 1:04}.jsonl":
        b"".join(canonical_json(record) for record in records[index:index + size])
        for index in range(0, len(records), size)
    }


def stable_batches(previous, records, size):
    """Keep each known ID in its previous batch, then fill vacancies with new IDs."""
    if not previous:
        return [records[index:index + size] for index in range(0, len(records), size)]
    remaining = indexed(records)
    result = []
    for rows in previous.values():
        retained = []
        for row in rows:
            if row["id"] in remaining:
                retained.append(remaining.pop(row["id"]))
        result.append(retained)
    incoming = iter(remaining.values())
    for group in result:
        while len(group) < size:
            next_record = next(incoming, None)
            if next_record is None:
                break
            group.append(next_record)
    while result and not result[-1]:
        result.pop()
    while group := list(islice(incoming, size)):
        result.append(group)
    return result


def manifest(records, sources, exclusions, size, source_build, deployment, batch_lengths=None):
    lengths = batch_lengths if batch_lengths is not None else [
        min(size, len(records) - i) for i in range(0, len(records), size)
    ]
    return {
        "schema": 1,
        "source_build": source_build,
        "deployment": deployment,
        "sources": sources,
        "excluded": exclusions,
        "batch_size": size,
        "record_count": len(records),
        "batch_count": len(lengths),
        "batch_lengths": lengths,
        "catalog_sha256": fingerprint([immutable(record) for record in records]),
    }
