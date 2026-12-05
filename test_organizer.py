#!/usr/bin/env python3
"""Unit tests for organizer.py (stdlib unittest only)."""
from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

import organizer


class OrganizerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def make_file(self, rel_path: str, content: bytes = b"data") -> Path:
        path = self.root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_organize_by_type_and_special_skips(self) -> None:
        self.make_file("invoice.pdf")
        self.make_file("photo.jpg")
        self.make_file("Screenshot 2026-01-01.png")
        self.make_file("archive.zip")
        self.make_file("unknown.xyz")
        self.make_file(".hidden.txt")
        self.make_file("partial.crdownload")
        self.make_file("movie.part")

        moved = organizer.organize(self.root, mode="type")
        self.assertEqual(moved, 5)
        self.assertTrue((self.root / "PDFs" / "invoice.pdf").exists())
        self.assertTrue((self.root / "Images" / "photo.jpg").exists())
        self.assertTrue((self.root / "Screenshots" / "Screenshot 2026-01-01.png").exists())
        self.assertTrue((self.root / "Archives" / "archive.zip").exists())
        self.assertTrue((self.root / "Other" / "unknown.xyz").exists())

        # Hidden files and active downloads stay untouched
        self.assertTrue((self.root / ".hidden.txt").exists())
        self.assertTrue((self.root / "partial.crdownload").exists())
        self.assertTrue((self.root / "movie.part").exists())
        self.assertTrue((self.root / organizer.HISTORY_NAME).exists())

    def test_dry_run_makes_no_changes(self) -> None:
        src = self.make_file("notes.txt")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            count = organizer.organize(self.root, dry_run=True)

        self.assertEqual(count, 1)
        self.assertIn("[dry run]", buf.getvalue())
        self.assertTrue(src.exists())
        self.assertFalse((self.root / "Text & Ebooks").exists())
        self.assertFalse((self.root / organizer.HISTORY_NAME).exists())

    def test_collision_renames_instead_of_overwriting(self) -> None:
        existing = self.make_file("PDFs/report.pdf", b"old")
        incoming = self.make_file("report.pdf", b"new")

        moved = organizer.organize(self.root, mode="type")
        self.assertEqual(moved, 1)
        self.assertFalse(incoming.exists())
        self.assertEqual(existing.read_bytes(), b"old")
        renamed = self.root / "PDFs" / "report (1).pdf"
        self.assertTrue(renamed.exists())
        self.assertEqual(renamed.read_bytes(), b"new")

    def test_recursive_same_name_collision_and_undo(self) -> None:
        self.make_file("a/dup.txt", b"first")
        self.make_file("b/dup.txt", b"second")

        moved = organizer.organize(self.root, mode="type", recursive=True)
        self.assertEqual(moved, 2)
        self.assertTrue((self.root / "Text & Ebooks" / "dup.txt").exists())
        self.assertTrue((self.root / "Text & Ebooks" / "dup (1).txt").exists())

        restored, skipped = organizer.undo(self.root)
        self.assertEqual((restored, skipped), (2, 0))
        self.assertEqual((self.root / "a/dup.txt").read_bytes(), b"first")
        self.assertEqual((self.root / "b/dup.txt").read_bytes(), b"second")
        self.assertFalse((self.root / "Text & Ebooks").exists())

    def test_modes_ext_date_and_date_folders(self) -> None:
        self.make_file("script.py")
        self.make_file("README")

        moved = organizer.organize(self.root, mode="ext")
        self.assertEqual(moved, 2)
        self.assertTrue((self.root / "PY" / "script.py").exists())
        self.assertTrue((self.root / "NO_EXTENSION" / "README").exists())

        organizer.undo(self.root)
        moved = organizer.organize(self.root, mode="type", date_folders=True)
        self.assertEqual(moved, 2)
        py_files = list((self.root / "Code").glob("*/script.py"))
        self.assertEqual(len(py_files), 1)
        self.assertRegex(py_files[0].parent.name, r"^\d{4}-\d{2}$")

        organizer.undo(self.root)
        moved = organizer.organize(self.root, mode="date")
        self.assertEqual(moved, 2)
        dated = list(self.root.glob("*/*/script.py"))
        self.assertEqual(len(dated), 1)
        self.assertRegex(dated[0].parent.parent.name, r"^\d{4}$")
        self.assertRegex(dated[0].parent.name, r"^\d{2}$")

    def test_undo_collision_creates_restored_suffix_and_keeps_nonempty_dir(self) -> None:
        self.make_file("doc.pdf", b"original")
        organizer.organize(self.root, mode="type")

        # Put a new file at original spot and another inside PDFs/
        self.make_file("doc.pdf", b"replacement")
        self.make_file("PDFs/keep.pdf", b"keep")

        restored, skipped = organizer.undo(self.root)
        self.assertEqual((restored, skipped), (1, 0))
        self.assertEqual((self.root / "doc.pdf").read_bytes(), b"replacement")
        self.assertEqual((self.root / "doc (restored).pdf").read_bytes(), b"original")
        self.assertTrue((self.root / "PDFs" / "keep.pdf").exists())

        # Undoing the same run again is a no-op
        self.assertEqual(organizer.undo(self.root), (0, 0))

    def test_undo_specific_run_and_all(self) -> None:
        self.make_file("one.pdf")
        organizer.organize(self.root, mode="type")
        self.make_file("two.jpg")
        organizer.organize(self.root, mode="type")

        history = organizer.load_history(self.root)
        self.assertEqual(len(history["runs"]), 2)
        first_id = history["runs"][0]["id"]

        # Dry-run undo should leave everything in place
        restored, skipped = organizer.undo(self.root, run_id=first_id, dry_run=True)
        self.assertEqual((restored, skipped), (1, 0))
        self.assertTrue((self.root / "PDFs" / "one.pdf").exists())

        # --all reverses both active runs via CLI
        rc = organizer.main(["undo", str(self.root), "--all"])
        self.assertEqual(rc, 0)
        self.assertTrue((self.root / "one.pdf").exists())
        self.assertTrue((self.root / "two.jpg").exists())

    def test_watch_respects_settle_time(self) -> None:
        fresh = self.make_file("fresh.pdf")

        # Large settle time ignores freshly written file
        organizer.watch(self.root, interval=0.0, settle=60.0, max_cycles=1)
        self.assertTrue(fresh.exists())

        # Zero settle time sorts it immediately
        organizer.watch(self.root, interval=0.0, settle=0.0, max_cycles=1)
        self.assertTrue((self.root / "PDFs" / "fresh.pdf").exists())

    def test_symlinks_are_ignored(self) -> None:
        target = self.make_file("sub/real.txt")
        link = self.root / "alias.txt"
        try:
            os.symlink(target, link)
        except OSError:
            self.skipTest("Symlink creation not permitted in this environment")

        moved = organizer.organize(self.root, mode="type")
        self.assertEqual(moved, 0)
        self.assertTrue(link.is_symlink())

    def test_cli_guardrails_and_history(self) -> None:
        missing = self.root / "does_not_exist"
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(organizer.main(["organize", str(missing)]), 1)
            self.assertEqual(organizer.main(["organize", str(Path.home())]), 1)
            self.assertEqual(organizer.main(["organize", str(Path(self.root.anchor))]), 1)
            self.assertEqual(organizer.main(["undo", str(self.root), "--all", "--dry-run"]), 1)

        self.make_file("song.mp3")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(organizer.main(["organize", str(self.root)]), 0)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(organizer.main(["history", str(self.root)]), 0)
        self.assertIn("[active]", buf.getvalue())
        self.assertIn("1 files", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
