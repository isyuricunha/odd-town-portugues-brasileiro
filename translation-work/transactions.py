"""Recoverable dirty-file transactions on the repository filesystem."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import time
import uuid

from workspace import canonical_json

STATE = ".translation-state"
MAX_COUNT = 10
MAX_BYTES = 512 * 1024 * 1024
MIN_FREE = 16 * 1024 * 1024
IDENTITY = re.compile(r"[0-9]{20}-[0-9a-f]{32}")
HEX_HASH = re.compile(r"[0-9a-f]{64}")


def safe_path(root, name):
    relative = PurePosixPath(name)
    if (relative.is_absolute() or relative.as_posix() != name or not relative.parts
            or any(part in {".", ".."} or ":" in part or "\\" in part
                   for part in relative.parts)):
        raise ValueError(f"caminho inválido: {name}")
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError(f"link recusado: {path}")
    return path


def managed(root, name):
    if not (name.startswith(("EN/", "PTBR/", "translation-work/translations/",
                             "translation-work/reports/"))
            or name == "translation-work/build-manifest.json"):
        raise ValueError(f"arquivo fora das áreas gerenciadas: {name}")
    return safe_path(root, name)


def read(path):
    if path.exists() and not path.is_file():
        raise ValueError(f"arquivo regular esperado: {path}")
    return path.read_bytes() if path.exists() else None


def digest(data):
    return sha256(data).hexdigest() if data is not None else None


def sync_dir(path):
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if data is None:
        path.unlink(missing_ok=True)
    else:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".txn-", delete=False) as file:
            temporary = Path(file.name)
            try:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            finally:
                file.close()
        try:
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    sync_dir(path.parent)


@contextmanager
def lock(root):
    state = safe_path(root, STATE)
    state.mkdir(exist_ok=True)
    with safe_path(state, "lock").open("a+b") as file:
        if os.name == "nt":
            import msvcrt
            file.seek(0)
            try:
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise ValueError("outra operação está em andamento") from error
        else:
            import fcntl
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ValueError("outra operação está em andamento") from error
        yield


def storage(root, kind):
    base = safe_path(root, STATE)
    return safe_path(base, kind)


def verify_receipt(root, folder, pending=False):
    if not IDENTITY.fullmatch(folder.name) or folder.is_symlink():
        raise ValueError(f"diretório de transação inválido: {folder}")
    receipt_bytes = read(safe_path(folder, "receipt.json"))
    if receipt_bytes is None:
        raise ValueError(f"transação sem recibo: {folder.name}")
    pairs = json.loads(receipt_bytes)
    if not isinstance(pairs, list) or not pairs:
        raise ValueError(f"recibo vazio ou inválido: {folder.name}")
    expected = {"receipt.json"}
    targets = set()
    for index, item in enumerate(pairs):
        if set(item) != {"name", "old", "new"} or any(
            item[side] is not None and not HEX_HASH.fullmatch(item[side]) for side in ("old", "new")
        ):
            raise ValueError(f"recibo inválido: {folder.name}")
        name = item["name"]
        managed(root, name)
        if name.casefold() in targets:
            raise ValueError(f"destino repetido: {name}")
        targets.add(name.casefold())
        for side in ("old", "new"):
            expected_hash = item[side]
            if side == "new" and not pending:
                continue
            if expected_hash is not None:
                filename = f"{index}.{side}"
                expected.add(filename)
                if digest(read(safe_path(folder, filename))) != expected_hash:
                    raise ValueError(f"checksum do backup inválido: {folder.name}/{filename}")
    if {path.name for path in folder.iterdir()} != expected:
        raise ValueError(f"inventário de transação inesperado: {folder.name}")
    return pairs


def refuse_pending(root):
    pending = storage(root, "pending")
    if pending.exists() and any(pending.iterdir()):
        raise ValueError("há transação interrompida; execute recover")


def recover(root):
    pending = storage(root, "pending")
    recovered = []
    if not pending.exists():
        return recovered
    for folder in sorted(pending.iterdir()):
        pairs = verify_receipt(root, folder, pending=True)
        for item in pairs:
            current = digest(read(managed(root, item["name"])))
            if current not in (item["old"], item["new"]):
                raise ValueError(f"edição externa durante recuperação: {item['name']}")
        for index, item in enumerate(pairs):
            old = read(safe_path(folder, f"{index}.old"))
            target = managed(root, item["name"])
            if digest(read(target)) != item["old"]:
                write(target, old)
        retire(root, folder)
        recovered.append(folder.name)
    return recovered


def snapshots(root):
    history = storage(root, "history")
    if not history.exists():
        return []
    result = []
    for folder in sorted(history.iterdir()):
        verify_receipt(root, folder)
        result.append((folder, sum(file.stat().st_size for file in folder.iterdir())))
    return result


def prune(root, dry_run, max_count=MAX_COUNT, max_bytes=MAX_BYTES):
    refuse_pending(root)
    previous = snapshots(root)
    total = sum(size for _, size in previous)
    removed = []
    while len(previous) > 1 and (len(previous) > max_count or total > max_bytes):
        folder, size = previous.pop(0)
        total -= size
        removed.append({"id": folder.name, "bytes": size})
        if not dry_run:
            retire(root, folder)
    return removed


def retire(root, folder):
    # Remove a verified snapshot from the live inventory in one filesystem operation.
    # Interruption during physical deletion cannot leave an invalid live receipt.
    trash = storage(root, "trash")
    trash.mkdir(exist_ok=True)
    destination = safe_path(trash, folder.name)
    if destination.exists():
        raise ValueError(f"transação já consta no descarte: {folder.name}")
    os.replace(folder, destination)
    sync_dir(folder.parent)
    sync_dir(trash)
    shutil.rmtree(destination)


def rollback(root):
    refuse_pending(root)
    saved = snapshots(root)
    if not saved:
        raise ValueError("não há snapshot local recuperável")
    folder, _ = saved[-1]
    receipt = verify_receipt(root, folder)
    if any(item["name"].startswith("PTBR/") or
           item["name"] == "translation-work/build-manifest.json" for item in receipt):
        raise ValueError("a última transação é um build; use o histórico Git para recuperar a versão")
    observed = {item["name"]: item["new"] for item in receipt}
    changes = {item["name"]: read(safe_path(folder, f"{index}.old"))
               for index, item in enumerate(receipt)}
    return commit(root, changes, observed=observed)


def commit(root, changes, *, observed=None, max_count=MAX_COUNT, max_bytes=MAX_BYTES):
    """Commit under lock; readers reject a generation with a pending journal."""
    refuse_pending(root)
    prior = {}
    for name, data in changes.items():
        old = read(managed(root, name))
        if old != data:
            prior[name] = old
    if observed is not None:
        for name, expected in observed.items():
            if digest(read(managed(root, name))) != expected:
                raise ValueError(f"arquivo alterado desde a leitura: {name}")
    if not prior:
        return []
    receipt = [{"name": name, "old": digest(old), "new": digest(changes[name])}
               for name, old in prior.items()]
    receipt_bytes = canonical_json(receipt)
    old_size = sum(len(data or b"") for data in prior.values()) + len(receipt_bytes)
    new_size = sum(len(changes[name] or b"") for name in prior)
    if max_count < 1 or old_size > max_bytes:
        raise ValueError(f"transação exige retenção mínima de {old_size} bytes e um snapshot")
    if shutil.disk_usage(root).free < old_size + 2 * new_size + MIN_FREE:
        raise ValueError("espaço insuficiente para gravação e recuperação")
    snapshots(root)
    name = f"{time.time_ns():020}-{uuid.uuid4().hex}"
    pending = storage(root, "pending")
    history = storage(root, "history")
    committed = storage(root, "committed")
    for directory in (pending, history, committed):
        directory.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=pending.parent,
                                     prefix="staging-") as directory:
        stage = Path(directory) / name
        for index, (target, old) in enumerate(prior.items()):
            if old is not None:
                write(stage / f"{index}.old", old)
            if changes[target] is not None:
                write(stage / f"{index}.new", changes[target])
        write(stage / "receipt.json", receipt_bytes)
        journal = pending / name
        for item in receipt:
            if digest(read(managed(root, item["name"]))) != item["old"]:
                raise ValueError(f"edição externa durante preparação: {item['name']}")
        os.replace(stage, journal)
        sync_dir(pending)
    for index, item in enumerate(receipt):
        target = managed(root, item["name"])
        if digest(read(target)) != item["old"]:
            raise ValueError(f"edição externa durante gravação: {item['name']}")
        write(target, read(journal / f"{index}.new"))
    for item in receipt:
        if digest(read(managed(root, item["name"]))) != item["new"]:
            raise ValueError(f"gravação não confirmada: {item['name']}")
    os.replace(journal, committed / name)
    sync_dir(committed)
    sync_dir(pending)
    finish_completed(root)
    prune(root, False, max_count, max_bytes)
    return list(prior)


def finish_completed(root):
    """Carry already committed receipts into history after a possible interruption."""
    completed = storage(root, "committed")
    if not completed.exists():
        return
    history = storage(root, "history")
    history.mkdir(exist_ok=True)
    for folder in sorted(completed.iterdir()):
        if not IDENTITY.fullmatch(folder.name) or folder.is_symlink():
            raise ValueError(f"diretório de transação inválido: {folder}")
        receipt = json.loads(read(safe_path(folder, "receipt.json")))
        for index, item in enumerate(receipt):
            stage = safe_path(folder, f"{index}.new")
            if stage.exists():
                if digest(read(stage)) != item["new"]:
                    raise ValueError(f"staging adulterado em {folder.name}")
                stage.unlink()
        verify_receipt(root, folder)
        os.replace(folder, history / folder.name)
        sync_dir(history)
        sync_dir(completed)

