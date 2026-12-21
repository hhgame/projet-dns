import tempfile
import unittest
from pathlib import Path

from import_lists import normalize_domain, read_domains


class ImportListTests(unittest.TestCase):
    def test_reads_domain_and_hosts_formats(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "domains.txt"
            path.write_text(
                "# comment\nads.example.com\n0.0.0.0 tracker.example.net # inline\n",
                encoding="utf-8",
            )

            self.assertEqual(
                read_domains(path),
                ["ads.example.com", "tracker.example.net"],
            )

    def test_normalizes_case_trailing_dot_and_idna(self):
        self.assertEqual(
            normalize_domain("M\u00fcnich.example."),
            "xn--mnich-kva.example",
        )

    def test_rejects_invalid_domain_with_line_number(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.txt"
            path.write_text("bad_domain.example\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, r"invalid\.txt:1"):
                read_domains(path)

    def test_refuses_empty_list(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "empty.txt"
            path.write_text("# no entries\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "no domains found"):
                read_domains(path)


if __name__ == "__main__":
    unittest.main()
