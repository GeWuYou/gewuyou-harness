"""Exercise the upstream LF snapshot fix without its repository-only generator."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import validate_data


class CatalogLineEndingsTests(unittest.TestCase):
    def test_lf_and_crlf_validate_but_content_changes_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            shutil.copytree(validate_data.DATA_DIR, data)
            names = ("google-fonts.csv", "google-font-licenses.json", "icons.csv", "phosphor-icons-upstream.json")
            summary = json.loads((data / "catalog-summary.json").read_text())
            licenses = json.loads((data / "google-font-licenses.json").read_text())
            phosphor = json.loads((data / "phosphor-icons-upstream.json").read_text())
            with patch.object(validate_data, "DATA_DIR", data):
                for newline in (b"\n", b"\r\n"):
                    for name in names:
                        path = data / name
                        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", newline))
                    problems = []
                    validate_data._check_catalog_summary(summary, licenses, phosphor, problems)
                    self.assertEqual(problems, [], newline)
                path = data / "icons.csv"
                path.write_bytes(path.read_bytes() + b"\r\n")
                problems = []
                validate_data._check_catalog_summary(summary, licenses, phosphor, problems)
                self.assertIn("[catalog:summary] stale snapshot for icons.csv", problems)


if __name__ == "__main__":
    unittest.main()
