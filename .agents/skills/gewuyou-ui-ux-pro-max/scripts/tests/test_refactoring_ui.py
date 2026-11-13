"""Check predeclared task queries against actual ranked UX results."""
import json
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from core import search


class RefactoringUIRetrievalTests(unittest.TestCase):
    def test_expected_issues_rank_within_top_three(self):
        fixture = json.loads((SCRIPTS / "tests/fixtures/refactoring-ui-cases.json").read_text())
        for case in fixture["cases"]:
            with self.subTest(query=case["query"]):
                output = search(case["query"], case["domain"], case["withinTop"])
                actual = [row["Issue"] for row in output["results"]]
                self.assertIn(case["expectedIssue"], actual, actual)


if __name__ == "__main__":
    unittest.main()
