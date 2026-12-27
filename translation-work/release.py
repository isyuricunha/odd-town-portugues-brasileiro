"""Publish a verified Odd Town PT-BR build on the canonical GitHub repository."""

from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import os
import re
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from build import verify
from catalog import PATCH
from toolkit import ROOT, WORK, load, source_checks
from transactions import managed, read
from workspace import canonical_json, indexed

REPO = "isyuricunha/odd-town-portugues-brasileiro"
WEB = f"https://github.com/{REPO}"
ASSET = "PTBR.zip"
SEMVER = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
SHA = re.compile(r"[0-9a-f]{40}")
NATIVE_RECEIPT = re.compile(r"<!-- odd-town-pak-sha256: ([0-9a-f]{64}) -->")
LABELS = {"dialogue": "Diálogos", "interface": "Menus e interface", "gameplay": "Textos de jogo"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("API redirecionou a solicitação; credenciais não foram encaminhadas")


class Client:
    def __init__(self, token, transport=None, sleep=time.sleep):
        if not token:
            raise ValueError("token de publicação ausente")
        self.token = token
        self.transport = transport or self.http
        self.sleep = sleep

    @staticmethod
    def http(request):
        try:
            with build_opener(NoRedirect).open(request, timeout=60) as response:
                return response.status, response.read()
        except HTTPError as error:
            return error.code, error.read()

    def request(self, method, path="", data=None, *, missing=False, upload=False):
        if path and (not path.startswith("/") or path.startswith("//")):
            raise ValueError("endpoint inválido")
        host = "uploads.github.com" if upload else "api.github.com"
        headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {self.token}",
                   "User-Agent": "Odd-Town-PTBR", "X-GitHub-Api-Version": "2022-11-28"}
        if data is not None:
            headers["Content-Type"] = "application/zip" if upload else "application/json"
        body = data if upload or data is None else canonical_json(data)
        request = Request(f"https://{host}/repos/{REPO}{path}", body, headers, method=method)
        for attempt in range(3):
            try:
                status, raw = self.transport(request)
            except URLError:
                if method != "GET" or attempt == 2:
                    raise
            else:
                if status == 404 and missing:
                    return None
                if 200 <= status < 300:
                    return json.loads(raw) if raw else None
                if method != "GET" or status not in {429, 500, 502, 503, 504} or attempt == 2:
                    raise ValueError(f"GitHub HTTP {status}: {method} {path}; verifique acesso e permissões")
            self.sleep(2 ** attempt)

    def releases(self):
        rows = []
        for page in range(1, 101):
            items = self.request("GET", f"/releases?per_page=100&page={page}")
            rows.extend(items)
            if len(items) < 100:
                return rows
        raise ValueError("paginação de releases excedeu o limite")

    def tag(self, tag):
        ref = self.request("GET", "/git/ref/tags/" + quote(tag, safe=""), missing=True)
        if ref is None:
            return None
        obj = ref["object"]
        for _ in range(8):
            if obj["type"] == "commit" and SHA.fullmatch(obj["sha"]):
                return obj["sha"]
            if obj["type"] != "tag" or not SHA.fullmatch(obj["sha"]):
                break
            obj = self.request("GET", "/git/tags/" + obj["sha"])["object"]
        raise ValueError(f"referência Git inválida: {tag}")


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    if result.returncode:
        raise ValueError(f"Git recusou {' '.join(args)}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def package(root, receipt):
    if set(receipt["output"]) != {PATCH}:
        raise ValueError("inventário de arquivos não autorizado no ZIP")
    native = read(managed(root, f"PTBR/{PATCH}"))
    if not native or sha256(native).hexdigest() != receipt["output"][PATCH]:
        raise ValueError("o arquivo nativo mudou após a verificação")
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as zip_file:
        info = ZipInfo(PATCH, date_time=(1980, 1, 1, 0, 0, 0))
        info.external_attr = 0o100644 << 16
        zip_file.writestr(info, native, compress_type=ZIP_DEFLATED)
    data = output.getvalue()
    with ZipFile(BytesIO(data)) as zip_file:
        if zip_file.namelist() != [PATCH] or zip_file.testzip() or zip_file.read(PATCH) != native:
            raise ValueError("ZIP inválido")
    return data


def historic(root, commit):
    manifest = json.loads(git(root, "show", f"{commit}:{WORK}/manifest.json"))
    rows = []
    for index in range(1, manifest["batch_count"] + 1):
        data = git(root, "show", f"{commit}:{WORK}/batch-{index:04}.jsonl")
        rows.extend(json.loads(line) for line in data.splitlines())
    return indexed(rows)


def changes(previous, current):
    counts = Counter()
    for identity in previous.keys() | current.keys():
        old, new = previous.get(identity), current.get(identity)
        if old and new and (old["EN"], old["PTBR"]) == (new["EN"], new["PTBR"]):
            continue
        label = LABELS.get((new or old).get("category"), "Outros textos")
        verb = "incluídas" if old is None else "removidas" if new is None else "atualizadas"
        counts[label, verb] += 1
    return [f"- **{label}** — {count} entradas {verb}."
            for (label, verb), count in sorted(counts.items())]


def notes(tag, previous_tag, changelog, version):
    summary = "\n".join(changelog or [
        "- Atualização do pacote nativo com os mesmos textos em português."
    ])
    comparison = f"\n\n[Comparar versões]({WEB}/compare/{previous_tag}...{tag})" if previous_tag else ""
    return (
        f"# Odd Town em português brasileiro · {tag}\n\n"
        f"## 📦 Download\n\n[Baixar PTBR.zip]({WEB}/releases/download/{tag}/{ASSET}). "
        "O arquivo instalável está em Assets. Os arquivos Source code contêm o projeto.\n\n"
        f"## ✨ O que mudou\n\n{summary}{comparison}\n\n"
        "## 🛠️ Como instalar ou atualizar\n\n"
        "Feche o jogo e guarde uma cópia do pacote PT-BR anterior, se houver. "
        "Extraia o ZIP na pasta que contém o executável do jogo. "
        f"O arquivo deve ficar em `{PATCH}`. [Guia completo]({WEB}#como-instalar).\n\n"
        f"## 🎮 Compatibilidade\n\nPacote gerado para Odd Town {version} no Windows. "
        "Confira a versão do seu jogo antes da instalação.\n\n"
        "## 💬 Comunidade e suporte\n\n"
        f"[Vai Brasil no Discord](https://discord.gg/uFEwSMwUYb) · [Relatar problema]({WEB}/issues)\n\n"
        f"[Licença]({WEB}/blob/{tag}/LICENSE-CONTENT) · "
        f"[Permissão de integração oficial]({WEB}/blob/{tag}/GAME-DEVELOPER-PERMISSION.md)\n"
    )


def confirm_asset(release, *, zipped=None):
    assets = release["assets"]
    if len(assets) != 1 or assets[0]["name"] != ASSET or assets[0]["state"] != "uploaded":
        raise ValueError("release contém anexos inesperados ou incompletos")
    digest = assets[0].get("digest", "")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest or ""):
        raise ValueError("GitHub não confirmou o SHA-256 do anexo")
    if zipped is not None and (digest != "sha256:" + sha256(zipped).hexdigest()
                               or assets[0]["size"] != len(zipped)):
        raise ValueError("anexo existente diverge do ZIP verificado")


def publish(root, client, commit, ref):
    if not SHA.fullmatch(commit) or git(root, "rev-parse", "HEAD").decode().strip() != commit:
        raise ValueError("HEAD precisa coincidir com o SHA do disparo")
    if git(root, "status", "--porcelain", "--untracked-files=no").strip():
        raise ValueError("checkout contém alterações fora do commit")
    receipt = verify(root, load, source_checks)
    metadata = client.request("GET")
    if metadata["full_name"].lower() != REPO:
        raise ValueError("repositório de publicação divergente")
    branch = metadata["default_branch"]
    if ref != f"refs/heads/{branch}":
        raise ValueError("publicação restrita à branch padrão")
    endpoint = "/branches/" + quote(branch, safe="")

    def check_head():
        if client.request("GET", endpoint)["commit"]["sha"] != commit:
            raise ValueError("build superada pelo HEAD da branch padrão")

    check_head()
    releases = client.releases()
    stable = {}
    for release in releases:
        if release["draft"] or release["prerelease"]:
            continue
        match = SEMVER.fullmatch(release["tag_name"])
        if not match:
            raise ValueError("release estável com versão inválida")
        version = tuple(map(int, match.groups()))
        if version in stable:
            raise ValueError("releases estáveis duplicadas")
        stable[version] = release
    previous_tag = previous_sha = None
    if stable:
        version = max(stable)
        previous = stable[version]
        previous_tag = previous["tag_name"]
        confirm_asset(previous)
        previous_sha = client.tag(previous_tag)
        if previous_sha is None:
            raise ValueError("tag da release anterior ausente")
        git(root, "merge-base", "--is-ancestor", previous_sha, commit)
        previous_hashes = NATIVE_RECEIPT.findall(previous.get("body") or "")
        if len(previous_hashes) > 1:
            raise ValueError("a release anterior tem recibos de pacote duplicados")
        if previous_hashes:
            previous_hash = previous_hashes[0]
        else:
            old = git(root, "show", f"{previous_sha}:PTBR/{PATCH}")
            previous_hash = sha256(old).hexdigest()
        if previous_hash == receipt["output"][PATCH]:
            return {"status": "unchanged", "tag": previous_tag}
        major, minor, patch = version
        tag = f"v{major}.{minor}.{patch + 1}"
    else:
        tag = "v1.0.0"
    matching = [item for item in releases if item["tag_name"] == tag]
    if len(matching) > 1 or any(not item["draft"] or item["prerelease"] for item in matching):
        raise ValueError(f"versão ocupada: {tag}")
    tag_sha = client.tag(tag)
    if tag_sha and tag_sha != commit:
        raise ValueError(f"tag aponta para outro commit: {tag}")
    zipped = package(root, receipt)
    body = notes(tag, previous_tag, changes(historic(root, previous_sha) if previous_sha else {},
                                            historic(root, commit)), receipt["source_build"]["version"])
    body += f"\n<!-- odd-town-pak-sha256: {receipt['output'][PATCH]} -->\n"
    payload = {"tag_name": tag, "target_commitish": commit, "name": f"Odd Town PT-BR {tag}",
               "body": body, "draft": True, "prerelease": False}
    check_head()
    if not tag_sha:
        # Draft releases may have no ref until publication; create it at the verified SHA.
        client.request("POST", "/git/refs", {"ref": f"refs/tags/{tag}", "sha": commit})
    if client.tag(tag) != commit:
        raise ValueError("tag criada em um commit divergente")
    draft = matching[0] if matching else client.request("POST", "/releases", payload)
    number = int(draft["id"])
    path = f"/releases/{number}"
    draft = client.request("GET", path)
    if not draft["draft"] or draft["tag_name"] != tag:
        raise ValueError("o rascunho mudou durante a publicação")
    if not draft["assets"]:
        client.request("POST", path + "/assets?" + urlencode({"name": ASSET}), zipped, upload=True)
    confirm_asset(client.request("GET", path), zipped=zipped)
    check_head()
    client.request("PATCH", path, {**payload, "draft": False})
    published = client.request("GET", path)
    if published["draft"] or published["prerelease"] or published["tag_name"] != tag or client.tag(tag) != commit:
        raise ValueError("publicação não confirmada")
    confirm_asset(published, zipped=zipped)
    return {"status": "published", "tag": tag, "asset": ASSET}


def main():
    try:
        if os.environ.get("GITHUB_REPOSITORY") != REPO:
            raise ValueError("repositório fora da configuração de publicação")
        result = publish(ROOT, Client(os.environ.get("GH_TOKEN")), os.environ["GITHUB_SHA"],
                         os.environ["GITHUB_REF"])
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"erro: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
