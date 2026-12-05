from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import urlsplit
from zipfile import ZipFile

WORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORK))
from build import candidate_receipt
from catalog import PATCH
from release import ASSET, Client, REPO, changes, publish
from sources import DEPLOYMENT
from workspace import batches, canonical_json, manifest


class GitHub:
    def __init__(self):
        self.tags = {}
        self.releases = {}
        self.calls = []
        self.head = None
        self.fail_upload = False

    def __call__(self, request):
        parsed = urlsplit(request.full_url)
        prefix = f"/repos/{REPO}"
        assert parsed.path.startswith(prefix)
        path = parsed.path[len(prefix):]
        method = request.method
        self.calls.append((method, parsed.netloc, path, parsed.query))
        status = 200
        if method == "GET" and path == "":
            payload = {"full_name": REPO, "default_branch": "main"}
        elif method == "GET" and path == "/branches/main":
            payload = {"commit": {"sha": self.head}}
        elif method == "GET" and path == "/releases":
            payload = list(self.releases.values())
        elif method == "GET" and path.startswith("/git/ref/tags/"):
            tag = path.rsplit("/", 1)[-1]
            if tag not in self.tags:
                return 404, b"{}"
            payload = {"object": {"type": "commit", "sha": self.tags[tag]}}
        elif method == "POST" and path == "/git/refs":
            payload = json.loads(request.data)
            tag = payload["ref"].rsplit("/", 1)[-1]
            assert tag not in self.tags
            self.tags[tag] = payload["sha"]
            status = 201
        elif method == "POST" and path == "/releases":
            payload = json.loads(request.data)
            assert payload["draft"]
            number = len(self.releases) + 1
            payload.update(id=number, assets=[])
            self.releases[number] = payload
            status = 201
        else:
            parts = path.split("/")
            assert parts[1] == "releases"
            payload = self.releases[int(parts[2])]
            if method == "POST":
                assert parsed.netloc == "uploads.github.com"
                assert parsed.query == "name=PTBR.zip"
                assert not payload["assets"]
                if self.fail_upload:
                    self.fail_upload = False
                    return 503, b"{}"
                with ZipFile(BytesIO(request.data)) as zipped:
                    assert zipped.namelist() == [PATCH]
                asset = {"name": ASSET, "state": "uploaded", "size": len(request.data),
                         "digest": "sha256:" + sha256(request.data).hexdigest()}
                payload["assets"].append(asset)
                return 201, canonical_json(asset)
            if method == "PATCH":
                payload.update(json.loads(request.data))
        return status, canonical_json(payload)


class ReleaseTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args]).decode().strip()

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.server = GitHub()
        self.client = Client("fixture-token", self.server, lambda _: None)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def commit_build(self, data, text="fixture", *, generated=False):
        records = [{"id": "fixture", "EN": "Fixture", "PTBR": text, "category": "dialogue"}]
        info = manifest(records, {}, [], 500, {"version": "1.0.2"}, DEPLOYMENT)
        self.write("translation-work/translations/manifest.json", canonical_json(info))
        for name, content in batches(records, 500).items():
            self.write(f"translation-work/translations/{name}", content)
        receipt = candidate_receipt(info, records)
        receipt["output"] = {PATCH: sha256(data).hexdigest()}
        if generated:
            self.write(".gitignore", b"/PTBR/\n/translation-work/build-manifest.json\n")
            for name in (f"PTBR/{PATCH}", "translation-work/build-manifest.json"):
                self.git("rm", "--cached", "-f", "--ignore-unmatch", name)
        self.write("translation-work/build-manifest.json", canonical_json(receipt))
        self.write(f"PTBR/{PATCH}", data)
        self.write("LICENSE", b"not an attachment")
        self.git("add", ".")
        self.git("commit", "-qm", "fixture output")
        self.server.head = self.git("rev-parse", "HEAD")
        return self.server.head

    def run_publish(self, sha):
        return publish(self.root, self.client, sha, "refs/heads/main")

    def test_first_release_then_next_and_unchanged(self):
        first = self.commit_build(b"native v1")
        self.assertEqual(self.run_publish(first)["tag"], "v1.0.0")
        self.assertEqual(self.server.calls[0], ("GET", "api.github.com", "", ""))
        self.assertEqual(self.run_publish(first)["status"], "unchanged")
        second = self.commit_build(b"native v2", "fixture updated")
        self.assertEqual(self.run_publish(second)["tag"], "v1.0.1")
        notes = self.server.releases[2]["body"]
        self.assertIn("Diálogos", notes)
        self.assertIn("v1.0.0...v1.0.1", notes)
        self.assertIn("https://discord.gg/uFEwSMwUYb", notes)
        self.assertLess(notes.index("Download"), notes.index("Comunidade"))
        self.assertEqual([r["assets"][0]["name"] for r in self.server.releases.values()],
                         [ASSET, ASSET])

    def test_migrate_legacy_tag_then_publish_generated_output(self):
        first = self.commit_build(b"legacy native")
        self.run_publish(first)
        self.server.releases[1]["body"] = "Legacy release without a native receipt."
        second = self.commit_build(b"changed native", "shorter sign", generated=True)
        self.assertNotIn("PTBR/", self.git("ls-files"))
        self.assertEqual(self.run_publish(second)["tag"], "v1.0.1")
        self.assertEqual(self.run_publish(second)["status"], "unchanged")
        third = self.commit_build(b"changed native", "metadata only fixture", generated=True)
        self.assertEqual(self.run_publish(third)["status"], "unchanged")
        fourth = self.commit_build(b"another native", "another sign", generated=True)
        self.assertEqual(self.run_publish(fourth)["tag"], "v1.0.2")

    def test_resume_interrupted_draft(self):
        sha = self.commit_build(b"native v1")
        self.server.fail_upload = True
        with self.assertRaisesRegex(ValueError, "HTTP 503"):
            self.run_publish(sha)
        self.assertTrue(self.server.releases[1]["draft"])
        self.assertEqual(self.run_publish(sha)["tag"], "v1.0.0")
        self.assertEqual(len(self.server.releases), 1)
        self.assertEqual(len(self.server.tags), 1)

    def test_stale_remote_and_nonancestor(self):
        sha = self.commit_build(b"native v1")
        self.server.head = "f" * 40
        with self.assertRaisesRegex(ValueError, "HEAD da branch"):
            self.run_publish(sha)
        self.server.head = sha
        self.run_publish(sha)
        second = self.commit_build(b"native v2")
        self.server.tags["v1.0.0"] = "e" * 40
        with self.assertRaisesRegex(ValueError, "merge-base"):
            self.run_publish(second)

    def test_unexpected_asset_fails_closed(self):
        sha = self.commit_build(b"native v1")
        self.run_publish(sha)
        self.server.releases[1]["assets"].append({"name": "LICENSE"})
        with self.assertRaisesRegex(ValueError, "anexos inesperados"):
            self.run_publish(sha)

    def test_http_errors_and_retry(self):
        for code in (401, 403, 404):
            client = Client("fixture", lambda request: (code, b"{}"))
            with self.assertRaisesRegex(ValueError, f"HTTP {code}"):
                client.request("GET")
        responses = iter([(429, b"{}"), (503, b"{}"), (200, b'{"ok":true}')])
        waits = []
        client = Client("fixture", lambda _: next(responses), waits.append)
        self.assertEqual(client.request("GET"), {"ok": True})
        self.assertEqual(waits, [1, 2])

    def test_change_categories_fall_back(self):
        rows = {"x": {"EN": "x", "PTBR": "fixture", "category": "unknown"}}
        self.assertIn("Outros textos", changes({}, rows)[0])
        self.assertEqual(changes(rows, rows), [])
