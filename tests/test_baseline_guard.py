"""Synthetic offline fixtures only. No production credentials or network access."""

from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest


MODULE_PATH = Path(__file__).resolve().parents[1] / "tools" / "baseline_guard.py"
SPEC = importlib.util.spec_from_file_location("baseline_guard", MODULE_PATH)
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


class GuardTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def write(self, path, data=b"ordinary baseline\n"):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data.encode() if isinstance(data, str) else data)
        return target

    def entry(self, path, data=b"ordinary baseline\n"):
        return {"path": path, "sha256": hashlib.sha256(data).hexdigest(),
                "size_bytes": len(data)}

    def manifest(self, entries, wrapper="entries"):
        document = entries if wrapper is None else {wrapper: entries}
        return self.write(guard.DEFAULT_MANIFEST, json.dumps(document))

    def verify_rules(self):
        return {item["rule"] for item in guard.verify_manifest(self.root)["issues"]}

    def scan_rules(self):
        return {item["rule"] for item in guard.scan_root(self.root)["findings"]}

    def cli(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            status = guard.main(["--root", str(self.root), *args])
        return status, json.loads(output.getvalue()), output.getvalue()


class ManifestTests(GuardTestCase):
    def test_valid_formats_and_self_hash_excluded(self):
        self.write("src/example.py")
        for wrapper in (None, "files", "entries"):
            with self.subTest(wrapper=wrapper):
                self.manifest([self.entry("src/example.py"),
                               {"path": guard.DEFAULT_MANIFEST}], wrapper)
                result = guard.verify_manifest(self.root)
                self.assertTrue(result["ok"])
                self.assertEqual(result["checked_files"], 1)
                self.assertEqual(result["skipped_self"], 1)

    def test_mutated_same_size_hash(self):
        self.write("src/example.py", b"Ordinary baseline\n")
        self.manifest([self.entry("src/example.py")])
        self.assertEqual(self.verify_rules(), {"hash_mismatch"})

    def test_mutated_size(self):
        self.write("src/example.py", b"short")
        self.manifest([self.entry("src/example.py")])
        self.assertEqual(self.verify_rules(), {"hash_mismatch", "size_mismatch"})

    def test_missing_file(self):
        self.manifest([self.entry("absent.py")])
        self.assertEqual(self.verify_rules(), {"missing_file"})

    def test_traversal_absolute_windows_and_noncanonical_paths(self):
        for path in ("../outside", "a/../../outside", "/etc/passwd", "C:/file",
                     "a\\file", "./file", "a//file", "file/", "", "file\0"):
            with self.subTest(path=path):
                self.manifest([self.entry(path)])
                result = guard.verify_manifest(self.root)
                self.assertEqual(result["checked_files"], 0)
                self.assertEqual(self.verify_rules(), {"unsafe_entry_path"})

    def test_symlink_escape_file_and_parent(self):
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside) / "outside.py"
            target.write_bytes(b"ordinary baseline\n")
            (self.root / "file.py").symlink_to(target)
            (self.root / "linked").symlink_to(outside, target_is_directory=True)
            self.manifest([self.entry("file.py"), self.entry("linked/outside.py")])
            self.assertEqual(self.verify_rules(), {"symlink_escape"})

    def test_in_root_symlink_is_rejected(self):
        target = self.write("target.py")
        (self.root / "linked.py").symlink_to(target)
        self.manifest([self.entry("linked.py")])
        self.assertEqual(self.verify_rules(), {"symlink_not_allowed"})

    def test_directory_is_not_a_file(self):
        (self.root / "directory").mkdir()
        self.manifest([self.entry("directory")])
        self.assertEqual(self.verify_rules(), {"unreadable_or_nonregular_file"})

    def test_empty_and_self_only_manifests_fail(self):
        self.manifest([])
        self.assertEqual(self.verify_rules(), {"empty_manifest"})
        self.manifest([{"path": guard.DEFAULT_MANIFEST}])
        self.assertEqual(self.verify_rules(), {"no_source_files_verified"})

    def test_duplicate_and_invalid_metadata(self):
        self.write("src/example.py")
        self.manifest([self.entry("src/example.py"), self.entry("src/example.py")])
        self.assertEqual(self.verify_rules(), {"duplicate_entry"})
        for field, value in (("sha256", "not a digest"), ("size_bytes", True),
                             ("size_bytes", -1), ("size_bytes", "18")):
            with self.subTest(field=field, value=value):
                entry = self.entry("src/example.py")
                entry[field] = value
                self.manifest([entry])
                self.assertEqual(self.verify_rules(), {"invalid_entry_metadata"})

    def test_invalid_unreadable_manifest_and_schema(self):
        self.assertEqual(self.verify_rules(), {"manifest_unreadable_or_invalid"})
        self.write(guard.DEFAULT_MANIFEST, "{bad json")
        self.assertEqual(self.verify_rules(), {"manifest_unreadable_or_invalid"})
        for document in ({}, {"entries": "wrong"}, "string", 12):
            self.write(guard.DEFAULT_MANIFEST, json.dumps(document))
            self.assertEqual(self.verify_rules(), {"invalid_manifest_entries"})
        self.manifest([42, {}])
        self.assertEqual(self.verify_rules(), {"invalid_entry", "unsafe_entry_path"})

    def test_manifest_symlink_and_manifest_traversal(self):
        self.write("actual.json", "[]")
        path = self.root / guard.DEFAULT_MANIFEST
        path.parent.mkdir()
        path.symlink_to(self.root / "actual.json")
        self.assertEqual(self.verify_rules(), {"manifest_unreadable_or_invalid"})
        result = guard.verify_manifest(self.root, "../manifest.json")
        self.assertEqual(result["issues"], [{"rule": "unsafe_manifest_path"}])


class ScannerTests(GuardTestCase):
    def test_secret_paths_env_database_archive(self):
        expected = {".env": "real_env_file", ".env.production": "real_env_file",
                    "production.env": "real_env_file", "credentials.json": "credential_file",
                    "id_ed25519": "credential_file", "tls/server.pem": "credential_file",
                    "local.db": "database_file", "local.sqlite3": "database_file",
                    "local.db-wal": "database_file", "backup.zip": "archive_file",
                    "backup.tgz": "archive_file", "backup.tar.gz": "archive_file"}
        for path in expected:
            self.write(path)
        findings = guard.scan_root(self.root)["findings"]
        self.assertEqual({item["path"]: item["rule"] for item in findings}, expected)
        self.assertTrue(all(item["action"] == "quarantine_required" for item in findings))

    def test_installed_and_credential_directories_pruned(self):
        for path in (".venv/lib/secret.txt", "node_modules/pkg/a.js",
                     "site-packages/pkg/a.py", ".aws/credentials", ".ssh/id_rsa",
                     ".config/gcloud/config.json"):
            self.write(path)
        result = guard.scan_root(self.root)
        self.assertEqual(result["scanned_files"], 0)
        self.assertEqual(len(result["findings"]), 6)
        self.assertEqual(self.scan_rules(), {"installed_environment", "credential_directory"})

    def test_private_key_markers_have_actionable_lines(self):
        for marker in ("RSA PRIVATE KEY", "OPENSSH PRIVATE KEY", "EC PRIVATE KEY",
                       "ENCRYPTED PRIVATE KEY", "PRIVATE KEY"):
            with self.subTest(marker=marker):
                self.write("material.txt", "safe\n-----BEGIN " + marker + "-----\nbody\n")
                finding = guard.scan_root(self.root)["findings"][0]
                self.assertEqual(finding["rule"], "private_key_material")
                self.assertEqual(finding["line"], 2)
        self.write("material.txt", "PuTTY-User-Key-" + "File-3: ssh-rsa\n")
        self.assertIn("private_key_material", self.scan_rules())

    def test_literal_patterns_and_never_value_output(self):
        payload = "q7W9e2R4t6Y8u1I3o5P0a2S4d6F8g0H1"
        cases = (("gh" + "p_" + payload, "github_pat"),
                 ("github_" + "pat_" + payload, "github_pat"),
                 ("Jev" + "apikey" + payload, "jev_api_key"),
                 ("sk" + "-proj-" + payload, "sk_api_key"),
                 ("sk" + "-" + payload, "sk_api_key"))
        for value, rule in cases:
            with self.subTest(rule=rule):
                self.write("literal.txt", "heading\nembedded '" + value + "'\n")
                result = guard.scan_root(self.root)
                self.assertEqual(result["findings"][0]["rule"], rule)
                self.assertEqual(result["findings"][0]["line"], 2)
                self.assertNotIn(value, json.dumps(result))
                status, summary, raw = self.cli("--scan-only")
                self.assertEqual(status, 1)
                self.assertNotIn(value, raw)
                self.assertNotIn(payload, raw)
                self.assertFalse(summary["ok"])

    def test_jev_hex_literal_format_and_redaction(self):
        first = hashlib.sha256(b"synthetic jev first segment").hexdigest()[:37]
        second = hashlib.sha256(b"synthetic jev second segment").hexdigest()
        value = "api" + "key_" + first + "_" + second
        self.write("literal.txt", "safe\n'" + value + "'\n")
        result = guard.scan_root(self.root)
        self.assertEqual(result["findings"], [
            {"rule": "jev_api_key", "path": "literal.txt", "line": 2,
             "action": "quarantine_required"}])
        _status, _summary, raw = self.cli("scan", str(self.root))
        self.assertNotIn(value, raw)
        self.assertNotIn(first, raw)
        self.assertNotIn(second, raw)
        for invalid in ("apikey_" + first + "_" + second[:-1],
                        "apikey_" + first[:31] + "_" + second,
                        "apikey_" + first + "_" + second + "1",
                        "prefixapikey_" + first + "_" + second,
                        "apikey_" + "0" * 37 + "_" + "0" * 64):
            self.write("literal.txt", invalid)
            self.assertEqual(guard.scan_root(self.root)["findings"], [])

    def test_high_entropy_assignments_only(self):
        value = "q7W9e2R4t6Y8u1I3o5P0a2S4d6F8g0H1"
        for name in ("TOKEN", "DB_PASSWORD", "client_secret", "api_key", "auth_token"):
            for assignment in (name + "=" + value, name + ' = "' + value + '"',
                               '"' + name + '": "' + value + '"'):
                with self.subTest(name=name, assignment_style=assignment[:8]):
                    self.write("config.txt", "safe\n" + assignment + "\n")
                    result = guard.scan_root(self.root)
                    self.assertEqual(result["findings"], [
                        {"path": "config.txt", "line": 2,
                         "rule": "high_entropy_secret_assignment",
                         "action": "quarantine_required"}])
                    self.assertNotIn(value, json.dumps(result))

    def test_mixed_case_high_entropy_assignment_without_digits(self):
        value = "qWeRtYuIoPaSdFgHjKlZxCvBnMmNpQrSt"
        self.write("config.txt", "password=" + value + "\n")
        self.assertEqual(self.scan_rules(), {"high_entropy_secret_assignment"})

    def test_obvious_placeholders_and_non_secret_assignments_allowed(self):
        lines = ["TOKEN=short", "password=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                 "secret=${SECRET_FROM_ENV}", "secret=os.environ['SECRET']",
                 "api_key=https://example.invalid/1234567890",
                 "token=YOUR_TOKEN_REPLACE_ME_123456789", "secret='{{ vault.secret }}'",
                 "password='change_me_before_use_123456789'",
                 "description=q7W9e2R4t6Y8u1I3o5P0a2S4d6F8g0H1",
                 "sha256=1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef",
                 "gh" + "p_" + "x" * 36,
                 "github_" + "pat_YOUR_TOKEN_PLACEHOLDER_123456789",
                 "sk" + "-YOUR_KEY_PLACEHOLDER_123456789",
                 "Jev" + "apikey" + "0" * 32]
        self.write(".env.example", "\n".join(lines))
        self.write(".env.production.template", "TOKEN=replace_me")
        self.write("credentials.json.sample", "{}")
        self.assertTrue(guard.scan_root(self.root)["ok"])

    def test_template_filename_does_not_hide_secret_contents(self):
        self.write(".env.example", "-----BEGIN " + "PRIVATE KEY-----\n")
        self.assertEqual(self.scan_rules(), {"private_key_material"})

    def test_git_excluded_and_symlinks_not_followed(self):
        self.write(".git/config", "-----BEGIN " + "PRIVATE KEY-----\n")
        self.write("nested/.git/config", "-----BEGIN " + "PRIVATE KEY-----\n")
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside) / "secret.txt"
            target.write_text("-----BEGIN " + "PRIVATE KEY-----\n")
            (self.root / "linked").symlink_to(outside, target_is_directory=True)
            (self.root / "linked.txt").symlink_to(target)
            result = guard.scan_root(self.root)
            self.assertEqual(result["excluded_git"], 2)
            self.assertEqual(result["scanned_files"], 0)
            self.assertEqual(self.scan_rules(), {"symlink_not_allowed"})

    def test_oversized_line_is_quarantined_not_silently_ignored(self):
        self.write("long.txt", b"a" * (guard.MAX_LINE_BYTES + 1))
        self.assertEqual(self.scan_rules(), {"oversized_line_unscanned"})

    def test_scan_missing_root_and_fifo_fail_closed(self):
        result = guard.scan_root(self.root / "missing")
        self.assertFalse(result["ok"])
        import os
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.root / "pipe")
            self.assertEqual(self.scan_rules(), {"unreadable_or_nonregular_file"})

    def test_scan_is_read_only(self):
        target = self.write(".env", "TOKEN=short\n")
        before = target.read_bytes(), target.stat().st_mtime_ns
        result = guard.scan_root(self.root)
        self.assertFalse(result["ok"])
        self.assertEqual((target.read_bytes(), target.stat().st_mtime_ns), before)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [".env"])

    def test_guard_and_synthetic_fixture_source_are_publishable(self):
        self.write("tools/baseline_guard.py", MODULE_PATH.read_bytes())
        self.write("tests/test_baseline_guard.py", Path(__file__).read_bytes())
        self.assertEqual(guard.scan_root(self.root)["findings"], [])


class WaiverTests(GuardTestCase):
    def defense(self, path="defense.py"):
        return self.write(path, "safe\n# " + "-----BEGIN " + "PRIVATE KEY-----\n")

    def record(self, path="defense.py", rule="private_key_material", line=2):
        return {"path": path, "sha256": hashlib.sha256((self.root / path).read_bytes()).hexdigest(),
                "rule": rule, "line": line, "reason": "Reviewed synthetic defense marker"}

    def waivers(self, records, wrapped=True):
        return self.write(guard.DEFAULT_WAIVERS,
                          json.dumps({"waivers": records} if wrapped else records))

    def assert_unwaived(self, result):
        self.assertFalse(result["ok"])
        self.assertEqual(result["waived_findings_count"], 0)
        self.assertEqual(result["waived_findings"], [])

    def test_exact_waiver_formats_and_safe_report(self):
        self.defense()
        record = self.record()
        record["reason"] = "review-note-never-echoed"
        for wrapped in (True, False):
            with self.subTest(wrapped=wrapped):
                self.waivers([record], wrapped)
                result = guard.scan_root(self.root)
                self.assertTrue(result["ok"])
                self.assertEqual(result["findings"], [])
                self.assertEqual(result["waived_findings_count"], 1)
                self.assertEqual(result["waived_findings"], [
                    {"path": "defense.py", "rule": "private_key_material", "line": 2,
                     "action": "waived_exact_review"}])
                status, summary, raw = self.cli("scan", str(self.root))
                self.assertEqual(status, 0)
                self.assertEqual(summary["scan"]["waived_findings_count"], 1)
                self.assertNotIn(record["reason"], raw)
                self.assertNotIn(record["sha256"], raw)
                self.assertNotIn("-----BEGIN " + "PRIVATE KEY-----", raw)

    def test_changed_file_bytes_fail_closed_even_outside_matching_line(self):
        self.defense()
        self.waivers([self.record()])
        self.write("defense.py", "changed\n# " + "-----BEGIN " + "PRIVATE KEY-----\n")
        result = guard.scan_root(self.root)
        self.assert_unwaived(result)
        self.assertEqual(self.scan_rules(), {"private_key_material", "waiver_hash_mismatch_or_unscanned"})

    def test_changed_record_digest_rule_or_line_never_waives(self):
        self.defense()
        for field, value in (("sha256", "0" * 64), ("rule", "github_pat"), ("line", 1)):
            with self.subTest(field=field):
                record = self.record()
                record[field] = value
                self.waivers([record])
                result = guard.scan_root(self.root)
                self.assert_unwaived(result)
                self.assertIn("private_key_material", {item["rule"] for item in result["findings"]})

    def test_removed_marker_makes_waiver_stale(self):
        self.defense()
        self.waivers([self.record()])
        self.write("defense.py", "safe\n# no marker\n")
        result = guard.scan_root(self.root)
        self.assert_unwaived(result)
        self.assertEqual(self.scan_rules(), {"waiver_hash_mismatch_or_unscanned"})

    def test_missing_default_and_explicit_disable_do_not_waive(self):
        self.defense()
        self.assert_unwaived(guard.scan_root(self.root))
        self.waivers([self.record()])
        self.assert_unwaived(guard.scan_root(self.root, waiver_path=None))

    def test_malformed_waiver_document_never_waives(self):
        self.defense()
        for document in ("{bad json", "null", '{"waivers": "wrong"}',
                         '{"waivers": [], "waivers": []}', '"string"'):
            self.write(guard.DEFAULT_WAIVERS, document)
            result = guard.scan_root(self.root)
            self.assert_unwaived(result)
            self.assertIn("private_key_material", self.scan_rules())

    def test_malformed_record_fields_and_generic_paths_never_waive(self):
        self.defense()
        cases = (("path", "*.py"), ("path", "../defense.py"), ("path", "/defense.py"),
                 ("path", ".git/config"), ("sha256", "not-a-digest"), ("sha256", 42),
                 ("rule", "*"), ("rule", []), ("line", True), ("line", 0),
                 ("line", "2"), ("reason", "  "), ("reason", None))
        for field, value in cases:
            with self.subTest(field=field, case_type=type(value).__name__):
                record = self.record()
                record[field] = value
                self.waivers([record])
                self.assert_unwaived(guard.scan_root(self.root))
                self.assertIn("waiver_record_invalid", self.scan_rules())
        for record in (42, {}, dict(self.record(), unexpected="not-allowed")):
            self.waivers([record])
            self.assert_unwaived(guard.scan_root(self.root))

    def test_one_bad_or_stale_record_disables_all_waivers(self):
        self.defense()
        self.defense("second.py")
        for bad in ({}, dict(self.record("second.py"), sha256="0" * 64)):
            self.waivers([self.record(), bad])
            result = guard.scan_root(self.root)
            self.assert_unwaived(result)
            self.assertEqual(sum(item["rule"] == "private_key_material"
                                 for item in result["findings"]), 2)

    def test_duplicate_record_fails_closed(self):
        self.defense()
        self.waivers([self.record(), self.record()])
        self.assert_unwaived(guard.scan_root(self.root))
        self.assertIn("waiver_record_duplicate", self.scan_rules())

    def test_high_entropy_and_path_hazards_are_nonwaivable(self):
        value = "q7W9e2R4t6Y8u1I3o5P0a2S4d6F8g0H1"
        self.write("assignment.py", "TOKEN=" + value + "\n")
        self.write(".env", "TOKEN=short\n")
        for record in (self.record("assignment.py", "high_entropy_secret_assignment", 1),
                       self.record(".env", "real_env_file", 1)):
            self.waivers([record])
            result = guard.scan_root(self.root)
            self.assert_unwaived(result)
            self.assertIn("waiver_record_invalid", self.scan_rules())
            self.assertIn("high_entropy_secret_assignment", self.scan_rules())
            self.assertIn("real_env_file", self.scan_rules())
            self.assertNotIn(value, json.dumps(result))

    def test_exact_content_waiver_cannot_hide_sensitive_path(self):
        self.defense(".env")
        self.waivers([self.record(".env")])
        result = guard.scan_root(self.root)
        self.assertFalse(result["ok"])
        self.assertEqual(result["waived_findings_count"], 1)
        self.assertEqual(self.scan_rules(), {"real_env_file"})

    def test_missing_target_and_target_symlink_fail_closed(self):
        target = self.defense()
        record = self.record()
        self.waivers([dict(record, path="absent.py")])
        self.assert_unwaived(guard.scan_root(self.root))
        self.assertIn("waiver_target_unsafe_or_missing", self.scan_rules())
        (self.root / "linked.py").symlink_to(target)
        self.waivers([dict(record, path="linked.py")])
        self.assert_unwaived(guard.scan_root(self.root))
        self.assertIn("waiver_target_unsafe_or_missing", self.scan_rules())

    def test_waiver_file_symlink_and_custom_path_traversal_fail_closed(self):
        self.defense()
        target = self.write("records.json", json.dumps([self.record()]))
        waiver = self.root / guard.DEFAULT_WAIVERS
        waiver.parent.mkdir()
        waiver.symlink_to(target)
        result = guard.scan_root(self.root)
        self.assert_unwaived(result)
        self.assertIn("waiver_file_invalid", self.scan_rules())
        result = guard.scan_root(self.root, waiver_path="../waivers.json")
        self.assert_unwaived(result)
        self.assertIn("unsafe_waiver_path", {item["rule"] for item in result["findings"]})

    def test_waiver_does_not_apply_to_same_rule_on_other_line(self):
        self.defense()
        self.write("defense.py", (self.root / "defense.py").read_bytes()
                   + ("# -----BEGIN " + "PRIVATE KEY-----\n").encode())
        self.waivers([self.record()])
        result = guard.scan_root(self.root)
        self.assertFalse(result["ok"])
        self.assertEqual(result["waived_findings_count"], 1)
        self.assertEqual(result["findings"][0]["line"], 3)


class CLITests(GuardTestCase):
    def test_verify_and_scan_positional_root_commands(self):
        self.write("src/example.py")
        self.manifest([self.entry("src/example.py")])
        status, result, _raw = self.cli("verify", str(self.root))
        self.assertEqual(status, 0)
        self.assertEqual(result["integrity"]["checked_files"], 1)
        self.assertIsNone(result["scan"])
        self.write(".env")
        status, result, _raw = self.cli("scan", str(self.root))
        self.assertEqual(status, 1)
        self.assertIsNone(result["integrity"])
        self.assertEqual(result["scan"]["findings"][0]["rule"], "real_env_file")

    def test_default_verification_and_combined_scan_json(self):
        self.write("src/example.py")
        self.manifest([self.entry("src/example.py")])
        status, result, _raw = self.cli()
        self.assertEqual(status, 0)
        self.assertTrue(result["integrity"]["ok"])
        self.assertIsNone(result["scan"])
        self.write(".env", "TOKEN=short")
        status, result, _raw = self.cli("--scan")
        self.assertEqual(status, 1)
        self.assertTrue(result["integrity"]["ok"])
        self.assertFalse(result["scan"]["ok"])

    def test_scan_only_and_optional_scan_root(self):
        self.write("sub/clean.txt")
        self.write(".env")
        status, result, _raw = self.cli("--scan-only", "--scan", str(self.root / "sub"))
        self.assertEqual(status, 0)
        self.assertIsNone(result["integrity"])
        self.assertEqual(result["scan"]["scanned_files"], 1)

    def test_failure_is_json_and_does_not_echo_invalid_manifest_values(self):
        value = "sensitive-untrusted-metadata"
        self.manifest([{"path": "../" + value, "sha256": value, "size_bytes": value}])
        status, result, raw = self.cli()
        self.assertEqual(status, 1)
        self.assertFalse(result["ok"])
        self.assertNotIn(value, raw)


if __name__ == "__main__":
    unittest.main()
