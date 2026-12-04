"""Inventory the verified player-text families in Odd Town 1.0.2."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
import re

from odd_town import BASE_TEXT, rebuild, scan

CONTENT = "PixelCity/Content/"
PATCH = "PixelCity/Content/Paks/OddTown_PTBR_P.pak"
SOURCE_PAK = "PixelCity/Content/Paks/PixelCity-Windows.pak"
MAIN_MENU = CONTENT + "Main_Menu/Main_Menu"
ROLES = ("speaker", "addressee", "referent")
SCENE_OWNER = re.compile(r"NPC[_-]+(?:AI|NEW-AI)[_-]+(?:Story[_-])?(Eliot|Justine|Huguette|Luc|Pierre)(?=[_.-]|$)")


def category(path: str) -> str | None:
    relative = path.removeprefix(CONTENT)
    if relative.startswith("ANIMATION/AI/NPC-AI/"):
        return "dialogue"
    if relative.startswith(("Main_Menu/", "FirstPerson/UI/Widgets/", "FirstPerson/Input/",
                            "CHARACTERS/Talk_Widget/")):
        return "interface"
    if relative.startswith(("FirstPerson/Maps/", "FirstPerson/Blueprints/",
                            "Interact_Objects/")):
        return "gameplay"
    return None


def role(name, certainty, *evidence, gender=None):
    result = {"name": name, "certainty": certainty, "evidence": list(evidence)}
    if gender is not None:
        result["gender"] = gender
    return result


def context(path: str, group: str, key: str = "", source: str = "") -> dict:
    result = {name: {"certainty": "unknown"} for name in ROLES}
    stem = Path(path).stem
    match = SCENE_OWNER.search(stem) if group == "dialogue" else None
    if match:
        result["scene_character"] = role(match[1], "asset-name", path)
    if key == "65DAEA7E436A19EE2FD5E892E1E9EA8E" and stem == "NPC-AI_Pierre" and source.startswith("I am Pierre!"):
        result["speaker"] = role("Pierre", "self-identification", f"{path}#{key}")
    if (key == "EF23EC2747BB64AE1D0FD286BAC3A7FF" and stem == "NPC-AI_Justine_Appart"
            and source.startswith("His name is Claude") and "He's my friend" in source):
        result["speaker"] = role("Justine", "scene-and-neighboring-lines", f"{path}#{key}",
                                 "NPC_AI_Story_Luc_New#9A8A0A934197BE9CEF195689F30A3966",
                                 gender="feminine")
        result["referent"] = role("Claude", "explicit-pronouns", f"{path}#{key}",
                                  gender="masculine")
    if (match and match[1] == "Huguette" and "young man" in source
            and key in {"D61CC42249156579B1D7929151D284C0", "0D869B0847F4B46B2F2CA6A107AEA13D",
                        "1F6906854470B46D81E83FB4A0C3DDD2", "F46F8B3C44540DF09BAF7B9F4D15C8DC",
                        "6D4100E44EA1276392CA909537683125", "0DD03A264D0755D6736EE583FB9ABD49"}):
        result["speaker"] = role("Huguette", "scene-and-neighboring-lines", f"{path}#{key}",
                                 "NPC_AI_Story_Luc_New#DD2BEB7A46AFE57FAB7F368CF97CB143",
                                 gender="feminine")
        result["addressee"] = role("protagonist", "explicit-address", f"{path}#{key}",
                                   gender="masculine")
    return result


def inventory(root: Path):
    """Return records and source receipts from the extracted virtual tree."""
    records = []
    sources = {}
    seen_paths = set()
    excluded = []
    content_root = root / CONTENT
    if not content_root.is_dir():
        raise ValueError(f"diretório de conteúdo ausente: {content_root}")
    for payload_path in sorted(content_root.rglob("*.uexp")):
        relative = payload_path.relative_to(root).as_posix()
        if payload_path.is_symlink() or not payload_path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"caminho de fonte fora da raiz: {relative}")
        payload = payload_path.read_bytes()
        if not BASE_TEXT.search(payload):
            continue
        group = category(relative)
        if group is None:
            excluded.append(relative)
            continue
        headers = [payload_path.with_suffix(ext) for ext in (".uasset", ".umap")]
        headers = [path for path in headers if path.is_file()]
        if len(headers) != 1:
            raise ValueError(f"cabeçalho ausente ou ambíguo: {relative}")
        header_path = headers[0]
        if header_path.is_symlink() or not header_path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"cabeçalho fora da raiz: {relative}")
        header = header_path.read_bytes()
        units = scan(header, payload)
        if not units:
            continue
        if rebuild(header, payload, {}) != (header, payload):
            raise ValueError(f"reconstrução sem alterações divergiu: {relative}")
        header_name = header_path.relative_to(root).as_posix()
        for name, data in ((header_name, header), (relative, payload)):
            if name.casefold() in seen_paths:
                raise ValueError(f"colisão de caminhos: {name}")
            seen_paths.add(name.casefold())
            sources[name] = sha256(data).hexdigest()
        occurrences = Counter(unit.key for unit in units)
        seen_keys = set()
        for row, unit in enumerate(units):
            if unit.key in seen_keys:
                continue
            seen_keys.add(unit.key)
            records.append({
                "id": relative + "#" + unit.key,
                "row": row,
                "source_file": relative,
                "header_file": header_name,
                "key": unit.key,
                "EN": unit.source,
                "PTBR": "",
                "category": group,
                "occurrences": occurrences[unit.key],
                "context": context(relative, group, unit.key, unit.source),
            })
    if not any(record["source_file"] == MAIN_MENU + ".uexp" for record in records):
        raise ValueError("menu principal conhecido ausente no catálogo")
    return records, sources, excluded
