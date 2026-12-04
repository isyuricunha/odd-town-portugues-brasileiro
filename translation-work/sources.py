"""Import and reconcile read-only Odd Town source assets."""

from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import os

from catalog import CONTENT, PATCH, SOURCE_PAK, inventory
import transactions as txn
from workspace import canonical_json, manifest, stable_batches, validate_translation

WORK = "translation-work/translations"
MANIFEST = WORK + "/manifest.json"
REPORT = "translation-work/reports/latest-sync.json"
DEPLOYMENT = {"original_pak": SOURCE_PAK, "patch": PATCH, "mount_point": "../../../",
              "pak_version": "V11"}


def valid_installation(path):
    if not (path / SOURCE_PAK).is_file():
        return False
    appid = path / "PixelCity/Binaries/Win64/steam_appid.txt"
    return not appid.is_file() or appid.read_text(encoding="utf-8-sig").strip() == "2688780"


def find_game(explicit):
    if explicit is not None:
        path = explicit.resolve()
        if not (path / SOURCE_PAK).is_file():
            raise ValueError(f"pacote original ausente em {path / SOURCE_PAK}")
        if not valid_installation(path):
            raise ValueError(f"Steam App ID incompatível em {path}")
        return path
    locations = []
    env = os.getenv("ODD_TOWN_GAME_ROOT")
    if env:
        locations.append(Path(env))
    locations.append(Path.cwd())
    steam_roots = [Path.home() / ".local/share/Steam", Path.home() / ".steam/steam"]
    default = os.getenv("ProgramFiles(x86)")
    if default:
        steam_roots.append(Path(default) / "Steam")
    for steam in steam_roots:
        libraries = [steam]
        config = steam / "steamapps/libraryfolders.vdf"
        if config.is_file():
            paths = re.findall(r'"path"\s+"((?:[^"\\]|\\.)*)"', config.read_text(encoding="utf-8-sig"))
            libraries.extend(Path(value.replace("\\\\", "\\")) for value in paths)
        locations.extend(library / "steamapps/common/Odd Town" for library in libraries)
    valid = {path.resolve() for path in locations if valid_installation(path)}
    if len(valid) != 1:
        raise ValueError("instalação ausente ou ambígua; informe --game-root")
    return valid.pop()


def repak(executable, *args):
    path = executable or shutil.which("repak")
    if path is None:
        raise ValueError("repak ausente; informe --repak com o caminho do executável")
    result = subprocess.run([str(path), *map(str, args)], capture_output=True,
                            text=True, encoding="utf-8", errors="replace", check=False)
    if result.returncode:
        raise ValueError(f"repak falhou ({result.returncode}): {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def import_game(game, dest, executable):
    pak = game / SOURCE_PAK
    initial = pak.stat()
    info = repak(executable, "info", pak)
    if not all(line in info.splitlines() for line in
               ("mount point: ../../../", "version: V11", "encrypted index: false")):
        raise ValueError("pacote original incompatível: esperado V11, montagem ../../../ e índice aberto")
    listing = repak(executable, "list", pak).splitlines()
    names = set()
    if not listing:
        raise ValueError("pacote sem inventário")
    for path in listing:
        txn.safe_path(dest, path)
        if path.casefold() in names:
            raise ValueError(f"colisão no pacote: {path}")
        names.add(path.casefold())
    if any(path.endswith(".locres") and path.startswith(CONTENT) for path in listing):
        raise ValueError("pacote usa .locres; é preciso adaptar o inventário para o novo formato")
    repak(executable, "unpack", "-q", "-o", dest, "-i", CONTENT.rstrip("/"), pak)
    end = pak.stat()
    if (initial.st_ino, initial.st_size, initial.st_mtime_ns) != (
        end.st_ino, end.st_size, end.st_mtime_ns
    ):
        raise ValueError("o pacote original mudou durante a extração")


def reconcile_sources(root, candidate, source_build, current, size, dry_run=False):
    from workspace import reconcile
    records, sources, exclusions = inventory(candidate)
    if current:
        previous_manifest, previous, old_batches, observed = current
        records, entries = reconcile(previous, records)
        prior_sources = previous_manifest["sources"]
        version = source_build or previous_manifest["source_build"]
        size = previous_manifest["batch_size"]
    else:
        entries = [{"change": "added", "id": record["id"]} for record in records]
        old_batches, observed, prior_sources = {}, {}, {}
        version = source_build
    if version is None:
        raise ValueError("informe --version e --game-build na importação inicial")
    for row in records:
        validate_translation(row)
    layout = stable_batches(old_batches, records, size)
    records = [row for group in layout for row in group]
    proposed = manifest(records, sources, exclusions, size, version, DEPLOYMENT,
                        [len(group) for group in layout])
    if current and "batch_lengths" not in previous_manifest and not entries and not (
        sources != prior_sources or version != previous_manifest["source_build"]
    ):
        proposed = previous_manifest
    changes = {}
    native = []
    for path in sorted(prior_sources.keys() | sources.keys()):
        target = f"EN/{path}"
        old, new = prior_sources.get(path), sources.get(path)
        actual = txn.digest(txn.read(txn.managed(root, target)))
        observed[target] = actual
        if old != new:
            native.append({"path": path, "old": old, "new": new})
        if actual != new:
            data = txn.read(txn.safe_path(candidate, path)) if new is not None else None
            if txn.digest(data) != new:
                raise ValueError(f"fonte alterada durante planejamento: {path}")
            changes[target] = data
    packed = {
        f"{WORK}/batch-{index:04}.jsonl": b"".join(canonical_json(row) for row in group)
        for index, group in enumerate(layout, 1)
    }
    for index, (name, data) in enumerate(packed.items()):
        if old_batches.get(name) != layout[index]:
            changes[name] = data
    changes.update({name: None for name in old_batches.keys() - packed.keys()})
    if not current or proposed != previous_manifest:
        changes[MANIFEST] = canonical_json(proposed)
    report = {"from": current[0]["catalog_sha256"] if current else None,
              "to": proposed["catalog_sha256"], "entries": entries, "native": native}
    if entries or native:
        changes[REPORT] = canonical_json(report)
    if not dry_run:
        report["written"] = txn.commit(root, changes, observed=observed)
    return report


def run(root, args, load, *, compare=False):
    def execute():
        exists = txn.managed(root, MANIFEST).exists()
        if args.command == "extract" and exists:
            raise ValueError("catálogo já existe; use sync para manter o progresso")
        if args.command == "sync" and not exists:
            raise ValueError("catálogo ausente; use extract")
        current = load(root) if exists else None
        version = None
        if args.version or args.game_build:
            if not args.version or not args.game_build:
                raise ValueError("informe --version e --game-build em conjunto")
            version = {"version": args.version, "build": args.game_build, "platform": "Windows"}
        dry = compare or args.dry_run
        extract_installation = args.command == "extract" and (
            args.game_root is not None or (args.source_root is None and not (root / "EN").is_dir())
        )
        if args.command == "extract" and args.game_root and args.source_root:
            raise ValueError("use apenas --game-root ou --source-root")
        if args.command == "update-sources" or extract_installation:
            with TemporaryDirectory(prefix="odd-town-import-") as directory:
                candidate = Path(directory) / "sources"
                import_game(find_game(args.game_root), candidate, args.repak)
                return reconcile_sources(root, candidate, version, current, args.batch_size, dry)
        candidate = (args.source_root or (root / "EN")).resolve()
        if candidate == root or candidate.is_relative_to(root / "PTBR"):
            raise ValueError("a raiz de fontes deve ser EN ou uma árvore de assets extraídos")
        return reconcile_sources(root, candidate, version, current, args.batch_size, dry)

    if compare or args.dry_run:
        return execute()
    with txn.lock(root):
        txn.finish_completed(root)
        return execute()
