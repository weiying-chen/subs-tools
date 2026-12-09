from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import ref_subs
import finalize_subs


class AllReferencesTest(TestCase):
    def test_archive_and_active_batches_share_one_bundle(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            programme = root / "key-to-wisdom"
            for batch, title in (
                (programme / "2025" / "1203", "Archived"),
                (programme / "1203", "Active"),
            ):
                (batch / "output").mkdir(parents=True)
                (batch / "edited").mkdir()
                (batch / "output" / f"人文講堂_{title}_al.docx").touch()
                (batch / "edited" / f"人文講堂_{title}_final.docx").touch()
            with patch.object(ref_subs, "docx_to_txt", return_value="Example"):
                self.assertEqual(ref_subs.refresh_all(root, "人文講堂"), 0)
            bundle = (programme / "refs.md").read_text()
            self.assertIn("# 2025/1203", bundle)
            self.assertLess(bundle.index("## 人文講堂_Archived"), bundle.index("## 人文講堂_Active"))

    def test_loads_programme_slugs_from_shared_map(self):
        self.assertEqual(ref_subs.SERIES_SLUGS["大愛真健康"], "easy-fitness")

    def test_programme_folder_identifies_unprefixed_archive_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            programme = root / "daily-life-at-jing-si-abode"
            batch = programme / "2025" / "1203"
            (batch / "output").mkdir(parents=True)
            (batch / "edited").mkdir()
            (batch / "output" / "97_example_al.docx").touch()
            final = batch / "edited" / "97_example_final.docx"
            final.touch()
            self.assertEqual(finalize_subs.reference_target(final), (root, "精舍日常"))
            with patch.object(ref_subs, "docx_to_txt", return_value="Example"):
                self.assertEqual(ref_subs.refresh_all(root, "精舍日常"), 0)
            self.assertIn("## 97_example", (programme / "refs.md").read_text())

    def test_nested_batch_is_discovered_and_refreshes_at_workspace_root(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            batch = root / "key-to-wisdom" / "episode"
            (batch / "output").mkdir(parents=True)
            (batch / "edited").mkdir()
            final = batch / "edited" / "人文講堂_example_final.docx"
            self.assertEqual(ref_subs.discover_sources(root), [batch])
            self.assertEqual(finalize_subs.reference_target(final), (root, "人文講堂"))

    def test_flat_bundle_keeps_pairs_from_partly_edited_folder(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            batch = root / "example"
            for subfolder in ("output", "edited"):
                (batch / subfolder).mkdir(parents=True)
            (batch / "output" / "人文講堂_paired_al.docx").touch()
            (batch / "output" / "人文講堂_pending_al.docx").touch()
            (batch / "edited" / "人文講堂_paired_final.docx").touch()
            with patch.object(ref_subs, "docx_to_txt", return_value="Example"):
                self.assertEqual(ref_subs.refresh_all(root, "人文講堂"), 0)
            bundle = (root / "key-to-wisdom" / "refs.md").read_text()
            self.assertIn("人文講堂_paired", bundle)
            self.assertNotIn("人文講堂_pending", bundle)
