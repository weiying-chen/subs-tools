from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import import_subs


class ImportSubsTest(TestCase):
    def test_sets_up_docx_batches_before_copying_absolute_path(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "key-to-wisdom" / "2026-12-08"
            second = root / "easy-fitness" / "2026-12-08"
            plan = {first: [Path("lecture.docx")], second: [Path("exercise.txt")]}
            with patch("import_subs.subprocess.run") as run:
                self.assertEqual(import_subs.setup_and_copy(plan, root), 0)
                setup, clipboard = run.call_args_list
                self.assertEqual(setup.args[0][-1], str(first))
                self.assertEqual(setup.kwargs["cwd"], first)
                self.assertNotIn("--force", setup.args[0])
                self.assertEqual(clipboard.args[0], ["wl-copy"])
                self.assertEqual(clipboard.kwargs["input"], str(first))
