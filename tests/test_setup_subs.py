import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


SETUP_MODULE_PATH = Path(__file__).resolve().parents[1] / "setup_subs.py"


def test_space_separated_timestamp_row_preserves_subtitle_spaces():
    module = load_module("setup_subs", SETUP_MODULE_PATH)
    assert module.parse_paragraph_row("00:00:03:00 00:00:05:03 Subtitle  text") == (
        "00:00:03:00",
        "00:00:05:03",
        "Subtitle  text",
    )


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


setup_module = load_module("setup_subs", SETUP_MODULE_PATH)


class SetupSubsOutputTest(unittest.TestCase):
    def test_editable_text_omits_thumbnail_section(self) -> None:
        content = setup_module.render_output_content([], is_baseline=False)

        self.assertNotIn("THUMBNAIL:", content)
        self.assertIn("INTRO:\n\nBODY:", content)


class SetupSubsYoutubeTest(unittest.TestCase):
    def test_youtube_download_command_targets_docx_directory(self) -> None:
        with mock.patch.object(
            setup_module.Path,
            "home",
            return_value=Path("/home/tester"),
        ):
            command = setup_module.build_youtube_download_command(
                "https://www.youtube.com/watch?v=tCL86SwAlFI",
                Path("/work/subs"),
            )

        self.assertEqual(
            command,
            [
                "yt-dlp",
                "--ignore-config",
                "--no-playlist",
                "--js-runtimes",
                "node",
                "--paths",
                "/work/subs",
                "https://www.youtube.com/watch?v=tCL86SwAlFI",
            ],
        )

    def test_youtube_download_retries_with_combined_format(self) -> None:
        failure = setup_module.subprocess.CalledProcessError(1, ["yt-dlp"])

        with (
            mock.patch.object(setup_module.shutil, "which", return_value="/usr/bin/yt-dlp"),
            mock.patch.object(
                setup_module.tempfile,
                "mkdtemp",
                return_value="/work/subs/.setup-subs-download-123",
            ),
            mock.patch.object(setup_module.shutil, "rmtree"),
            mock.patch.object(
                setup_module.subprocess,
                "run",
                side_effect=[failure, mock.DEFAULT],
            ) as run,
        ):
            setup_module.download_youtube_video(
                "https://www.youtube.com/watch?v=tCL86SwAlFI",
                Path("/work/subs"),
            )

        self.assertEqual(run.call_count, 2)
        first_command = run.call_args_list[0].args[0]
        fallback_command = run.call_args_list[1].args[0]
        self.assertNotIn("--format", first_command)
        self.assertIn("temp:/work/subs/.setup-subs-download-123", first_command)
        self.assertEqual(
            fallback_command[fallback_command.index("--format") + 1],
            "18",
        )
        self.assertNotIn("--extractor-args", fallback_command)

    def test_youtube_download_command_uses_exported_cookies(self) -> None:
        command = setup_module.build_youtube_download_command(
            "https://www.youtube.com/watch?v=tCL86SwAlFI",
            Path("/work/subs"),
            cookies_path=Path("/home/tester/.config/yt-dlp/youtube-cookies.txt"),
        )

        self.assertIn("--cookies", command)
        self.assertEqual(
            command[command.index("--cookies") + 1],
            "/home/tester/.config/yt-dlp/youtube-cookies.txt",
        )

    def test_youtube_download_cleans_private_temp_directory_after_failure(self) -> None:
        failure = setup_module.subprocess.CalledProcessError(1, ["yt-dlp"])

        with (
            mock.patch.object(setup_module.shutil, "which", return_value="/usr/bin/yt-dlp"),
            mock.patch.object(
                setup_module.tempfile,
                "mkdtemp",
                return_value="/work/subs/.setup-subs-download-123",
            ),
            mock.patch.object(setup_module.subprocess, "run", side_effect=failure),
            mock.patch.object(setup_module.shutil, "rmtree") as rmtree,
        ):
            with self.assertRaises(setup_module.subprocess.CalledProcessError):
                setup_module.download_youtube_video(
                    "https://www.youtube.com/watch?v=tCL86SwAlFI",
                    Path("/work/subs"),
                )

        rmtree.assert_called_once_with(
            Path("/work/subs/.setup-subs-download-123"),
            ignore_errors=True,
        )

    def test_first_url_is_found_in_docx_text(self) -> None:
        root = setup_module.ET.fromstring(
            f"""
            <w:document xmlns:w="{setup_module.W_NS}">
              <w:body><w:p><w:r><w:t>
                Source: https://youtu.be/tCL86SwAlFI
              </w:t></w:r></w:p></w:body>
            </w:document>
            """
        )

        self.assertEqual(
            setup_module.find_first_url_in_root(root),
            "https://youtu.be/tCL86SwAlFI",
        )

    def test_tcmaster_page_is_downloaded_directly(self) -> None:
        source_url = "https://tcmaster.daai.tv/2019/07/30/example/"

        with mock.patch.object(setup_module.urllib.request, "urlopen") as urlopen:
            self.assertEqual(
                setup_module.resolve_youtube_url(source_url),
                source_url,
            )
        urlopen.assert_not_called()

    def test_import_copies_matching_title_without_downloading(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            downloads = root / "downloads"
            batch = root / "batch"
            downloads.mkdir()
            batch.mkdir()
            video = downloads / "支氣管擴張症 中醫有解莊佳穎大愛學漢醫20231025 - 大愛學漢醫 (720p, h264).mp4"
            video.write_bytes(b"video")
            (downloads / "unrelated.mp4").write_bytes(b"other")
            docx = batch / "大愛學漢醫_支氣管擴張症 中醫有解.docx"
            url = "https://www.youtube.com/watch?v=ZWhrcbcrNwk"
            with (
                mock.patch.object(setup_module, "download_youtube_video") as download,
                mock.patch.object(setup_module, "copy_to_clipboard", return_value=True),
            ):
                self.assertEqual(setup_module.prepare_videos([(docx, url)], downloads), 0)
                self.assertEqual(setup_module.prepare_videos([(docx, url)]), 0)
            download.assert_not_called()
            self.assertTrue(video.exists())
            self.assertEqual((batch / video.name).read_bytes(), b"video")
            self.assertFalse((batch / "unrelated.mp4").exists())

    def test_duplicate_video_url_is_downloaded_once_per_run(self) -> None:
        youtube_url = "https://www.youtube.com/watch?v=tCL86SwAlFI"
        with tempfile.TemporaryDirectory() as tmpdir:
            docx_paths = [Path(tmpdir) / "one.docx", Path(tmpdir) / "two.docx"]
            for path in docx_paths:
                path.touch()

            args = SimpleNamespace(paths=docx_paths, mode="auto", out="both", force=False, skip_video=False)
            with (
                mock.patch.object(setup_module, "parse_args", return_value=args),
                mock.patch.object(setup_module, "extract_ts_lines", return_value=[]),
                mock.patch.object(
                    setup_module, "find_first_docx_url", return_value=youtube_url
                ),
                mock.patch.object(
                    setup_module, "resolve_youtube_url", return_value=youtube_url
                ),
                mock.patch.object(setup_module, "copy_to_clipboard", return_value=True),
                mock.patch.object(setup_module, "download_youtube_video") as download,
            ):
                self.assertEqual(setup_module.main(), 0)

        download.assert_called_once_with(youtube_url, docx_paths[0].parent)

    def test_download_failure_does_not_block_later_transcripts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            paths = [Path(tmpdir) / name for name in ("one.docx", "two.docx")]
            args = SimpleNamespace(paths=paths, mode="auto", out="both", force=False, skip_video=False)
            url = "https://www.youtube.com/watch?v=tCL86SwAlFI"

            def fail_download(*_args):
                self.assertTrue(paths[1].with_suffix(".txt").exists())
                self.assertTrue(paths[1].with_suffix(".baseline.txt").exists())
                raise RuntimeError("download failed")

            with (
                mock.patch.object(setup_module, "parse_args", return_value=args),
                mock.patch.object(setup_module, "gather_docx_paths", return_value=paths),
                mock.patch.object(setup_module, "extract_ts_lines", return_value=[]),
                mock.patch.object(setup_module, "find_first_docx_url", return_value=url),
                mock.patch.object(setup_module, "copy_to_clipboard", return_value=True),
                mock.patch.object(setup_module, "download_youtube_video", side_effect=fail_download),
            ):
                self.assertEqual(setup_module.main(), 1)


if __name__ == "__main__":
    unittest.main()
