from pathlib import Path
from subprocess import DEVNULL, run
import sys
import re
from tempfile import TemporaryDirectory
from unittest import TestCase

import move_subs


class MoveSubsTest(TestCase):
    def test_cli_moves_without_input(self):
        with TemporaryDirectory() as directory:
            home = Path(directory)
            source = home / "Downloads"
            source.mkdir()
            (source / "人文講堂_lecture.txt").touch()
            root = home / "subs"
            command = [sys.executable, move_subs.__file__, str(source), "--root", str(root)]
            preview = run([*command, "--dry-run"], stdin=DEVNULL, check=True, capture_output=True, text=True)
            self.assertIn("[target] ", preview.stdout)
            self.assertTrue((source / "人文講堂_lecture.txt").exists())
            moved = run(command, stdin=DEVNULL, check=True, capture_output=True, text=True)
            self.assertIn("[moved] ", moved.stdout)
            batches = list(root.glob("key-to-wisdom/*/人文講堂_lecture.txt"))
            self.assertEqual(len(batches), 1)
            self.assertIsNotNone(re.fullmatch(r"\d{4}", batches[0].parent.name))
            empty = run(command, stdin=DEVNULL, check=True, capture_output=True, text=True)
            self.assertIn("[skip] ", empty.stdout)

    def test_moves_only_unambiguous_programme_matches(self):
        with TemporaryDirectory() as directory:
            home = Path(directory)
            source = home / "Downloads"
            source.mkdir()
            root = home / "subs"
            existing = root / "key-to-wisdom" / "1208"
            existing.mkdir(parents=True)
            matches = ("人文講堂_演講.docx", "Key to Wisdom - Lecture.txt")
            unselected = ("notes.txt", "~$人文講堂.docx", "人文講堂_大愛學漢醫.txt")
            for name in (*matches, *unselected):
                (source / name).write_text(name, encoding="utf-8")

            plan = move_subs.build_plan(source, root, "1208")
            expected = root / "key-to-wisdom" / "1208-2"
            self.assertEqual(list(plan), [expected])
            self.assertFalse(expected.exists())
            move_subs.move_batches(plan)
            self.assertEqual({p.name for p in expected.iterdir()}, set(matches))
            self.assertEqual({p.name for p in source.iterdir()}, set(unselected))
