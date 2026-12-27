import hashlib
from pathlib import Path
import re
import sys
import unittest

WORK = Path(__file__).resolve().parents[1]
ROOT = WORK.parent
sys.path.insert(0, str(WORK))
from release import WEB, notes


PUBLIC_ATTRIBUTION = re.compile(
    r"(?i)\b(ella|sayuri|codex|chatgpt)\b|"
    r"(?:traduzid[ao]|testad[ao]|revisad[ao]) por Yuri\b"
)
LEGACY_STATUS = re.compile(r"(?i)release-state:\s*unavailable|0 textos traduzidos|tradução em preparação")


def public_claims(text):
    return bool(PUBLIC_ATTRIBUTION.search(text)), bool(LEGACY_STATUS.search(text))


class DocumentationTests(unittest.TestCase):
    def test_official_license_and_opt_in(self):
        license = (ROOT / "LICENSE-CONTENT").read_bytes()
        self.assertEqual(hashlib.sha256(license).hexdigest(),
                         "e66c269d4819aaab34b49ef5220c4ddab6756f21bb5180761a4eb8561f2b7bbd")
        permission = (ROOT / "GAME-DEVELOPER-PERMISSION.md").read_text(encoding="utf-8-sig")
        for text in ("Odd Town", "The Flying Baguette", "Hyperstrange", "non-exclusive", "royalty-free",
                     "affirmatively accepted", "English-language source text", "Attribution"):
            self.assertIn(text, permission)
        contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8-sig")
        self.assertIn("cada autor deve registrar em comentário próprio", contributing)
        self.assertIn("Se o consentimento faltar", contributing)
        self.assertIn("distribuição comercial", contributing)

    def test_player_page_and_workflow(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8-sig")
        self.assertEqual(public_claims(readme), (False, False))
        self.assertEqual(public_claims("Traduzido por Yuri"), (True, False))
        self.assertEqual(public_claims("Revisado por Ella"), (True, False))
        self.assertEqual(public_claims("Coordenação e manutenção — Yuri Cunha"), (False, False))
        self.assertEqual(public_claims("Tradução em preparação"), (False, True))
        self.assertNotRegex(readme, r"(?i)JSONL|manifesto|toolkit|SHA-256")
        self.assertRegex(readme, r"!\[Arte oficial de Odd Town[^\]]+\]\(https://shared\.akamai\.steamstatic\.com/")
        self.assertIn(f"{WEB}/releases", readme)
        self.assertIn("quando estiver disponível", readme)
        self.assertIn("https://discord.gg/uFEwSMwUYb", readme)
        for link in ("./LICENSE-CONTENT", "./GAME-DEVELOPER-PERMISSION.md", "./CONTRIBUTING.md"):
            self.assertIn(link, readme)
        for tag in ("v1.0.0", "v1.0.1", "v1.0.9"):
            self.assertEqual(public_claims(notes(tag, None, [], "1.0.2")), (False, False))
        workflow = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8-sig")
        self.assertNotIn("'PTBR/**'", workflow)
        for gate in ("'translation-work/translations/**'", "workflow_dispatch:", "contents: write",
                     "toolkit.py build", "steps.catalog.outputs.complete",
                     "python3 translation-work/release.py", "fetch-depth: 0",
                     "cancel-in-progress: false"):
            self.assertIn(gate, workflow)
