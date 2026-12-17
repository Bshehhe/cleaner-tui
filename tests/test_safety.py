import os
import tempfile
import unittest
from pathlib import Path

from main import safe_unlink_under_root


class SafeUnlinkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.outside = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.outside_root = Path(self.outside.name)
        self.device = self.root.stat().st_dev
        self.root_fd = os.open(
            self.root,
            os.O_RDONLY | getattr(os, "O_DIRECTORY", 0),
        )

    def tearDown(self):
        os.close(self.root_fd)
        self.temp.cleanup()
        self.outside.cleanup()

    def test_deletes_regular_file_inside_root(self):
        target = self.root / "nested"
        target.mkdir()
        file_path = target / "safe.txt"
        file_path.write_text("safe", encoding="utf-8")

        size = safe_unlink_under_root(
            self.root_fd, Path("nested/safe.txt"), self.device
        )

        self.assertEqual(size, 4)
        self.assertFalse(file_path.exists())

    def test_rejects_file_symlink_and_preserves_target(self):
        target = self.outside_root / "keep.txt"
        target.write_text("keep", encoding="utf-8")
        link = self.root / "link.txt"
        link.symlink_to(target)

        with self.assertRaises(ValueError):
            safe_unlink_under_root(self.root_fd, Path("link.txt"), self.device)

        self.assertTrue(link.is_symlink())
        self.assertEqual(target.read_text(encoding="utf-8"), "keep")

    def test_does_not_traverse_symlink_directory(self):
        target = self.outside_root / "keep.txt"
        target.write_text("keep", encoding="utf-8")
        (self.root / "linkdir").symlink_to(self.outside_root, target_is_directory=True)

        with self.assertRaises(OSError):
            safe_unlink_under_root(
                self.root_fd, Path("linkdir/keep.txt"), self.device
            )

        self.assertEqual(target.read_text(encoding="utf-8"), "keep")

    def test_rejects_parent_traversal(self):
        target = self.outside_root / "keep.txt"
        target.write_text("keep", encoding="utf-8")

        with self.assertRaises(ValueError):
            safe_unlink_under_root(
                self.root_fd, Path("../outside/keep.txt"), self.device
            )

        self.assertEqual(target.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
