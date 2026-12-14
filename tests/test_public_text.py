"""Public data must not carry restaurant sales, call, delivery or ad figures."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = [p for p in (ROOT / "data").iterdir() if p.suffix in (".json", ".txt")] + [ROOT / "server.py", ROOT / "README.md", ROOT / "CHANGELOG.md"]

FIGURES = re.compile(
    r"\$\s?\d[\d.,]*k\b"                                   # $69k
    r"|\d+% of sales|calls/month|calls a month|\d+% answered"
    r"|\bROAS\b[^.\n]{0,60}?\d+\.\d+x|\d+\.\d+x vs"
    r"|[\d,]{3,} (own )?deliveries|\d[\d.]*M RUB|\d+k (records|cards)|untaxed sales in \d+",
    re.I)


class PublicText(unittest.TestCase):
    def test_no_restaurant_figures(self):
        for p in FILES:
            with self.subTest(file=p.name):
                m = FIGURES.search(p.read_text(encoding="utf-8"))
                self.assertIsNone(m, m and m.group(0))

    def test_json_parses(self):
        for p in (ROOT / "data").glob("*.json"):
            with self.subTest(file=p.name):
                json.loads(p.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
