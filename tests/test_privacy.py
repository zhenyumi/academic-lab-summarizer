"""Synthetic privacy checks at the request, evidence, prose and delivery boundaries."""
import json
from urllib.parse import urlsplit
import re
from test_build_dossier import DossierCase, SKILL
from privacy import lookup_access, public_request, safe_public_url


class Privacy(DossierCase):
    def test_public_lookup_permissions_do_not_transfer(self):
        checks = dict(available=True, isolated=True, read_only=True, public_only=True)
        grant = {"index.search"}
        self.assertEqual(lookup_access("index.search", signed_out=True, **checks), "anonymous")
        self.assertEqual(lookup_access("index.search", signed_out=False, authorized=grant, **checks), "authorized")
        for other in ("index.save", "second.search", "index"):
            self.assertIsNone(lookup_access(other, signed_out=False, authorized=grant, **checks))
        for missing in checks:
            self.assertIsNone(lookup_access("index.search", signed_out=False, authorized=grant,
                                            **dict(checks, **{missing: False})))
        self.assertIsNone(lookup_access("index.search", signed_out=False, **checks))
        url = "https://example.org/one"
        for target, anonymous in ((url, False), (url + "/redirect", True)):
            with self.assertRaises(ValueError):
                public_request(target, [url], isolated=True, signed_out=anonymous)

    def test_sensitive_fields_and_logs_stop_without_echo(self):
        for item in [
            {"applicantCV": "PRIVATE_EXAMPLE"},
            {"extra": [{"user_affiliation": "PRIVATE_EXAMPLE"}]},
            {"个人偏好": "PRIVATE_EXAMPLE"},
            {"contact": {"email": "PRIVATE_EXAMPLE@example.org"}},
            {"extra_urls": ["https://example.org/redirect?next=%253Fapi_key%253DPRIVATE_EXAMPLE"]},
            {"lab_url": "https://example.org/?MaIlTo=PRIVATE_EXAMPLE%40example.org"},
            {"lab_url": "https://example.org/?user_id=PRIVATE_EXAMPLE"},
            {"lab_url": "https://PRIVATE_EXAMPLE@example.org/"},
            {"headers": {"Authorization": "Bearer PRIVATE_EXAMPLE"}},
        ]:
            with self.subTest(field=next(iter(item))):
                (self.folder / "publication_search_log.jsonl").write_text(json.dumps(item))
                output = self.invoke("--check", fail=True)
                self.assertIn("Privacy check", output)
                self.assertNotIn("PRIVATE_EXAMPLE", output)

        (self.folder / "publication_search_log.jsonl").unlink()
        (self.folder / "lab_pages.jsonl").write_bytes(
            self.alter("lab_pages.jsonl", fetched_at="PRIVATE_EXAMPLE")["lab_pages.jsonl"])
        self.assertNotIn("PRIVATE_EXAMPLE", self.invoke("--check", fail=True))

    def test_draft_and_source_labels_cannot_inject_links_or_private_material(self):
        _, docs, _ = self.compile(self.compose(self.files, "Important!{{site:1}}"))
        self.assertNotIn(b"![", docs["report.md"])
        for text in ("资料：/mnt/data/CV", "说明“/home/test/a”", r"位置：C:\Users\Mock\doc",
                     "x@example.org", "/home/test/file", "file:///tmp/some", "[x](javascript:foo)",
                     "https://example.org/other", '<img src="unsafe">', "![image](pic)", "cookie: private"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.compile(self.compose(self.files, text + " {{site:1}}"))
        files = self.alter("lab_pages.jsonl", title="[x](https://example.org/other)")
        with self.assertRaises(ValueError):
            self.compile(self.compose(files, "Text {{site:1}}"))
        for host in ("127.0.0.1", "10.1.1.1", "localhost", "example.internal"):
            self.assertFalse(safe_public_url(f"https://{host}/data"))

    def test_symlinks_cannot_redirect_inputs_or_exports(self):
        self.invoke()
        external = self.workspace / "unrelated"
        external.mkdir()
        (self.workspace / "reader").symlink_to(external, target_is_directory=True)
        self.invoke("--export-reader", fail=True)
        self.assertFalse(list(external.iterdir()))
        (self.folder / "publication_search_log.jsonl").symlink_to(external / "log")
        self.invoke("--check", fail=True)

    def test_fictional_material_uses_reserved_hosts_and_dummy_identifiers(self):
        for path in (SKILL / "examples").glob("*.sample.*"):
            contents = path.read_text()
            for url in re.findall(r'https?://[^\s"<>]+', contents):
                self.assertIn(urlsplit(url).hostname, ("example.org", "example.com", "example.net"))
            self.assertNotRegex(contents, r"\b10\.(?!0000/)\d{4,9}/")
