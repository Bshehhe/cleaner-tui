import os
import tempfile
import unittest
from pathlib import Path

from unittest.mock import patch

from main import safe_unlink_under_root, move_to_trash_under_root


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


    @patch("main.send2trash")
    def test_safe_mode_sends_regular_file_to_trash(self, trash):
        file_path = self.root / "restore-me.txt"
        file_path.write_text("restore", encoding="utf-8")
        size = move_to_trash_under_root(self.root, file_path, self.device)
        self.assertEqual(size, 7)
        trash.assert_called_once_with(str(file_path))

    @patch("main.send2trash")
    def test_safe_mode_rejects_symlink(self, trash):
        target = self.outside_root / "keep.txt"
        target.write_text("keep", encoding="utf-8")
        link = self.root / "link.txt"
        link.symlink_to(target)
        with self.assertRaises(ValueError):
            move_to_trash_under_root(self.root, link, self.device)
        trash.assert_not_called()
        self.assertEqual(target.read_text(encoding="utf-8"), "keep")

    @patch("main.send2trash")
    def test_safe_mode_rejects_file_outside_root(self, trash):
        target = self.outside_root / "keep.txt"
        target.write_text("keep", encoding="utf-8")
        with self.assertRaises(ValueError):
            move_to_trash_under_root(self.root, target, self.device)
        trash.assert_not_called()

    @patch("main.send2trash")
    def test_safe_mode_rejects_files_already_in_trash(self, trash):
        data_home = self.root / "xdg-data"
        trash_root = data_home / "Trash" / "files"
        trash_root.mkdir(parents=True)
        trashed_file = trash_root / "already-there.txt"
        trashed_file.write_text("trash", encoding="utf-8")
        with patch.dict(os.environ, {"XDG_DATA_HOME": str(data_home)}):
            with self.assertRaises(ValueError):
                move_to_trash_under_root(trash_root, trashed_file, self.device)
        trash.assert_not_called()

if __name__ == "__main__":
    unittest.main()
