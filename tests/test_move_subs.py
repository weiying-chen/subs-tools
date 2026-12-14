from pathlib import Path
from subprocess import DEVNULL, run
import sys
import re
from tempfile import TemporaryDirectory
from unittest import TestCase

import move_subs


class MoveSubsTest(TestCase):
    def test_daily_life_speaker_name_identifies_programme(self):
        self.assertEqual(
            move_subs.match_programme("124_格師父─生活規律。培養德格05.docx"),
            "daily-life-at-jing-si-abode",
        )

    def test_returned_edits_route_only_to_unique_matching_drafts(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "subs"
            downloads = Path(directory) / "Downloads"
            downloads.mkdir()
            batch = root / "key-to-wisdom" / "1202"
            archive = root / "key-to-wisdom" / "2025" / "1202"
            for folder in (batch, archive):
                (folder / "output").mkdir(parents=True)
                (folder / "edited").mkdir()
                (folder / "output" / "人文講堂_ambiguous_al.docx").touch()
            (batch / "output" / "人文講堂_plants_al.docx").touch()
            (archive / "output" / "97_garden_al.docx").touch()
            names = ("人文講堂_plants_al_el.docx", "97_garden_al_Shawn.docx")
            skipped = ("人文講堂_ambiguous_al_sy.docx", "人文講堂_unmatched_al_el.docx")
            for name in (*names, *skipped):
                (downloads / name).write_text(name)

            plan = move_subs.build_plan(downloads, root, "1209")
            self.assertEqual(set(plan), {batch / "edited", archive / "edited"})
            move_subs.move_batches(plan)
            self.assertTrue((batch / "edited" / names[0]).is_file())
            self.assertTrue((archive / "edited" / names[1]).is_file())
            self.assertEqual({file.name for file in downloads.iterdir()}, set(skipped))
            (downloads / names[0]).write_text("another edit")
            self.assertEqual(move_subs.build_plan(downloads, root, "1209"), {})
            self.assertEqual((batch / "edited" / names[0]).read_text(), names[0])

    def test_returned_edit_with_copy_number_routes_to_matching_draft(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "subs"
            downloads = Path(directory) / "Downloads"
            downloads.mkdir()
            batch = root / "key-to-wisdom" / "1207"
            (batch / "output").mkdir(parents=True)
            (batch / "edited").mkdir()
            (batch / "output" / "人文講堂_example_al.docx").touch()
            returned = downloads / "人文講堂_example_al_el 1.docx"
            returned.touch()

            plan = move_subs.build_plan(downloads, root, "1214")

            self.assertEqual(plan, {batch / "edited": [returned]})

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
