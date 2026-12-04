"""Regression tests for research/write_research_log.py.

The rejected table is rendered from rows read out of rejected.tsv, whose header is
`id<TAB>reason<TAB>batch`. An earlier version of the writer looked up `_batch` on those
rows, a key only ever injected for records read out of batches/batch_*.json, so any run
with a non-empty rejected.tsv died with `KeyError: '_batch'` before writing the log.

These tests build a throwaway copy of the research tree, run the script as a subprocess
and assert the log is produced. No file in the repository is touched.

Usage:
    python -m unittest Frontend.research.test_write_research_log
    python Frontend/research/test_write_research_log.py
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "write_research_log.py"

CANDIDATE_URL = "https://www.altnews.in/an-example-fact-check"
REJECTED_URL = "https://www.altnews.in/a-rejected-example"


def write_tree(root, rejected_lines, rejected_header="id\treason\tbatch"):
    """Lay out root/research + root/website exactly as the real repository does."""
    research = root / "research"
    (research / "logs").mkdir(parents=True)
    (research / "cache").mkdir()
    (research / "batches").mkdir()
    data = root / "website" / "src" / "data"
    data.mkdir(parents=True)

    shutil.copyfile(SCRIPT, research / "write_research_log.py")

    (research / "candidates.tsv").write_text(
        "source\turl\tfeed_date\n"
        f"Alt News\t{CANDIDATE_URL}\t2026-11-18\n"
        f"Alt News\t{REJECTED_URL}\t2026-11-18\n",
        encoding="utf-8",
    )
    (research / "logs" / "fetch.tsv").write_text(
        "url\thttp\ttext_chars\tsource\n"
        f"{CANDIDATE_URL}\t200\t4200\tAlt News\n"
        f"{REJECTED_URL}\t200\t4200\tAlt News\n",
        encoding="utf-8",
    )
    (research / "cache" / "batch_01.json").write_text(
        json.dumps([{"url": CANDIDATE_URL}, {"url": REJECTED_URL}]), encoding="utf-8"
    )
    (research / "batches" / "batch_01.json").write_text(
        json.dumps(
            {
                "batch": 1,
                "records": [
                    {
                        "record": {
                            "id": "shipped-example-claim",
                            "status": "false",
                            "category": "politics",
                            "fact_checker": "Alt News",
                            "claim": "A claim that was checked.",
                            "explanation": "Alt News found the clip was recorded years earlier.",
                        },
                        "provenance": {"url": CANDIDATE_URL},
                    }
                ],
                "excluded": [{"url": REJECTED_URL, "reason": "article too short to quote"}],
            }
        ),
        encoding="utf-8",
    )
    (research / "rejected.tsv").write_text(
        "\n".join([rejected_header] + rejected_lines) + "\n", encoding="utf-8"
    )
    (data / "claims.json").write_text(
        json.dumps(
            {
                "last_updated": "2026-11-18",
                "note": "test fixture",
                "claims": [
                    {
                        "id": "shipped-example-claim",
                        "status": "false",
                        "category": "politics",
                        "fact_checker": "Alt News",
                        "claim": "A claim that was checked.",
                        "explanation": "Alt News found the clip was recorded years earlier.",
                        "evidence": [{"url": CANDIDATE_URL}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return research


def run_script(research):
    return subprocess.run(
        [sys.executable, str(research / "write_research_log.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


class RejectedTableTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def log(self):
        return (self.root / "research" / "claims_research_log.md").read_text(encoding="utf-8")

    def test_rejected_row_with_batch_column(self):
        """The real rejected.tsv shape: header `batch`, no `_batch` key."""
        write_tree(self.root, ["old-example-claim\tno cached fetch for the url\tbatch_07.json"])
        result = run_script(self.root / "research")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("KeyError", result.stderr)
        log = self.log()
        self.assertIn("| id | reason | batch |", log)
        self.assertIn("| `old-example-claim` | no cached fetch for the url | batch_07.json |", log)
        self.assertIn("| records rejected by the merge gate | 1 |", log)

    def test_rejected_row_without_batch_column(self):
        """Legacy rejected.tsv with only id and reason still renders, with an empty cell."""
        write_tree(self.root, ["legacy-row\tquote not found", ""], rejected_header="id\treason")
        result = run_script(self.root / "research")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("| `legacy-row` | quote not found |  |", self.log())

    def test_no_rejected_rows(self):
        """Empty rejected.tsv keeps the original 'None.' wording and skips the table."""
        write_tree(self.root, [])
        result = run_script(self.root / "research")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("None. Every drafted record passed the gate.", self.log())

    def test_batch_column_survives_a_comment_row(self):
        """Header filtering ignores blank and '#' rows, matching read_tsv's guard."""
        write_tree(self.root, ["# a note row", "counted-claim\tmissing quote\tbatch_02.json"])
        result = run_script(self.root / "research")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        log = self.log()
        self.assertIn("| `counted-claim` | missing quote | batch_02.json |", log)
        self.assertNotIn("| `# a note row`", log)


if __name__ == "__main__":
    unittest.main(verbosity=2)
