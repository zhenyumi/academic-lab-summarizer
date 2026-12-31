"""Guard against accidental links from synthetic fixtures to real records."""
from pathlib import Path
import re
import unittest
from urllib.parse import urlsplit


class SyntheticExamples(unittest.TestCase):
    def test_reserved_hosts_and_dummy_identifiers(self):
        for path in Path(__file__).resolve().parents[1].glob("academic-lab-summarizer/**/examples/*.sample.*"):
            contents = path.read_text(encoding="utf-8-sig")
            for url in re.findall(r'https?://[^\s"<>]+', contents):
                with self.subTest(example=path.name, url=url):
                    self.assertIn(urlsplit(url).hostname, ("example.org", "example.com", "example.net"))
            self.assertNotRegex(contents, r"\b10\.(?!0000/)\d{4,9}/")
