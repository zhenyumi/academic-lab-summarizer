"""Offline reading tests using only invented records and reserved domains."""
from html.parser import HTMLParser
from pathlib import Path
import runpy
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/modules/synthesis/scripts"
BUILDER = runpy.run_path(str(SCRIPTS / "build_lab_summary_html.py"))


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids, self.links, self.tags = [], [], []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        fields = dict(attrs)
        if "id" in fields:
            self.ids.append(fields["id"])
        if tag == "a":
            self.links.append(fields)


def sample(language="en", private=False):
    work = {"candidate_id": 9, "title": "Imaginary record", "match_tier": "confirmed",
            "source_url": "https://example.org/list", "doi": "10.0000/example", "work_id": "example",
            "resources": [{"kind": "code", "version": "peer_reviewed", "work_id": "example",
                           "status": "verified", "url": "https://example.org/fictional-code"},
                          {"kind": "code", "version": "peer_reviewed", "work_id": "another",
                           "status": "verified", "url": "https://example.org/wrong"}]}
    works = {9: work, 11: {"candidate_id": 11, "title": "Uncertain example", "match_tier": "ambiguous",
                           "source_url": "https://example.org/ambiguous"},
             13: {"candidate_id": 13, "match_tier": "rejected", "title": "Excluded example"}}
    profile = {"reading_layout": 3, "lab_name": "Fictional & Co", "pi_name": "Example",
               "report_language": language, "as_of": "2031-04-25",
               "brief": [{"label": "Topic", "text": "Imaginary focus", "section": "themes",
                          "evidence_refs": ["site:1", "pub:9"]}],
               "section_order": ["funding", "positions"], "research_summary": "Fictional introduction.",
               "research_themes": [{"theme": "Example theme", "evidence_refs": ["site:1"]}],
               "limitations": ["Missing context."], "selection_gap": "Missing context."}
    sites = [{"evidence_id": 1, "source_url": "https://example.org/site", "snippet": "Invented finding."}]
    evidence = [{"candidate_id": 9, "source_url": "https://example.org/other", "description": "Extra source"}]
    notes = "## Memo\n\n[Note](https://example.org/notes) [site:1] <script>bad</script>"
    return BUILDER["_reading_html"](profile, {}, {}, sites, evidence, works, {9}, notes,
                                    private=([{}, {}, {}], {"example.json": ""}) if private else None)


class Layout(unittest.TestCase):
    def test_every_citation_has_a_unique_target_and_return_link(self):
        html = sample()
        page = Page(html)
        self.assertEqual(len(page.ids), len(set(page.ids)))
        self.assertTrue({"brief", "report", "coverage", "evidence-sources"} <= set(page.ids))
        self.assertEqual(1, page.tags.count("h1"))
        self.assertLess(page.ids.index("brief"), page.ids.index("funding"))
        self.assertLess(page.ids.index("funding"), page.ids.index("positions"))
        targets = [link["href"] for link in page.links]
        for link in page.links:
            if link["href"].startswith("#"):
                self.assertIn(link["href"][1:], page.ids)
            else:
                self.assertEqual(link["rel"], "noreferrer")
            if link.get("class") == "ref":
                self.assertEqual(targets.count("#" + link["id"]), 1)
        self.assertEqual(3, targets.count("#evidence-site-1"))
        for suffix in ("list", "other", "notes", "site"):
            self.assertIn("https://example.org/" + suffix, targets)
        for item in ("Fictional introduction.", "Missing context.", "Uncertain example", "Memo"):
            self.assertEqual(1, html.count(item))

    def test_reader_links_are_bound_to_the_correct_work(self):
        document = sample("zh")
        page = Page(document)
        self.assertEqual({("9", None): "https://doi.org/10.0000/example",
                          ("9", "0"): "https://example.org/fictional-code",
                          ("11", None): "https://example.org/ambiguous"},
                         {(a["data-work"], a.get("data-resource")): a["href"]
                          for a in page.links if "data-work" in a})
        for fragment in ("归属待核实", "核查日期", "编辑附注", "返回", "证据来源", "跳至要点"):
            self.assertIn(fragment, document)
        for marker in ("<script", "assets/", "artifacts/", "Excluded example", "example.org/wrong"):
            self.assertNotIn(marker, document)
        self.assertIn("artifacts/example.json", sample(private=True))

    def test_inline_styles_match_the_selected_layout(self):
        css = BUILDER["styles"](3)
        self.assertIn("<style>" + css + "</style>", sample())
        self.assertNotEqual(css, BUILDER["styles"]())
        self.assertEqual(BUILDER["styles"](2), BUILDER["styles"]())
        for marker in ("@media print", "max-width: 640px", ":focus-visible", "#contents:target"):
            self.assertIn(marker, css)
        self.assertNotIn("@import", css)
        self.assertNotIn("url(", css)


if __name__ == "__main__":
    unittest.main()
