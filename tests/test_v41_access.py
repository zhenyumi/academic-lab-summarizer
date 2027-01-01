"""Exercise public lookup decisions offline with synthetic operations."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "academic-lab-summarizer/scripts"))
try:
    from privacy import check_access_fields, lookup_access, public_request
finally:
    sys.path.pop(0)


class LookupAccess(unittest.TestCase):
    def setUp(self):
        self.action = "index.search"
        self.checks = dict(available=True, isolated=True, read_only=True, public_only=True)

    def test_anonymous_by_default_and_no_implicit_session(self):
        self.assertEqual(lookup_access(self.action, signed_out=True, **self.checks), "anonymous")
        self.assertIsNone(lookup_access(self.action, signed_out=False, **self.checks))
        self.assertIsNone(lookup_access(self.action, authorized=[self.action], **self.checks))

    def test_grant_is_scoped_to_the_current_operation_and_host(self):
        checks = dict(self.checks, signed_out=False, authorized={self.action})
        self.assertEqual(lookup_access(self.action, **checks), "authorized")
        for other in ("index.save", "second.search", "index", ""):
            self.assertIsNone(lookup_access(other, **checks))
        self.assertIsNone(lookup_access("index", **dict(checks, authorized=self.action)))
        self.assertIsNone(lookup_access(self.action, **dict(checks, available=False)))
        # A fresh task does not inherit the last grant.
        self.assertIsNone(lookup_access(self.action, signed_out=False, **self.checks))

    def test_permissions_cannot_override_missing_checks(self):
        for signed_out in (True, False):
            for field in self.checks:
                for value in (None, False, "unknown", 1):
                    with self.subTest(signed_out=signed_out, field=field, value=value):
                        checks = {**self.checks, field: value}
                        self.assertIsNone(lookup_access(self.action, signed_out=signed_out,
                                                       authorized=[self.action], **checks))

    def test_direct_requests_stay_signed_out(self):
        url = "https://example.org/papers"
        with self.assertRaises(ValueError):
            public_request(url, [url], isolated=True, signed_out=False)

    def test_log_provenance_is_optional_and_paired(self):
        check_access_fields({}, "legacy")
        check_access_fields({"channel": "index-api", "access_mode": "anonymous"}, "search")
        check_access_fields({"channel": "plugin", "access_mode": "authorized"}, "search")
        for row in ({"channel": "plugin"}, {"access_mode": "anonymous"}, {"channel": None},
                    {"channel": "plugin", "access_mode": "installed"},
                    {"channel": "PRIVATE_EXAMPLE@example.org", "access_mode": "authorized"}):
            with self.assertRaises(ValueError) as exc:
                check_access_fields(row, "lookup")
            self.assertNotIn("PRIVATE_EXAMPLE", str(exc.exception))
