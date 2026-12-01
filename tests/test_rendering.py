"""Renderer tests; all integration media are synthetic and tiny."""
from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock


class RenderingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            raise unittest.SkipTest("FFmpeg and ffprobe required for integration tests")
        cls.scratch = tempfile.TemporaryDirectory(prefix="clip-render-tests-")
        cls.root = Path(cls.scratch.name).resolve()
        punctuation = ": [x]; comma," if os.name != "nt" else " [x]; comma,"
        cls.source = cls.root / ("source 'é space" + punctuation + ".mp4")
        cls.silent = cls.root / "silent.mp4"
        common = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-n",
                  "-threads", "2", "-filter_threads", "2", "-f", "lavfi", "-i",
                  "testsrc2=size=160x90:rate=12:duration=2"]
        for path, audio in ((cls.source, True), (cls.silent, False)):
            args = list(common)
            if audio:
                args += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2"]
            args += ["-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p"]
            if audio:
                args += ["-c:a", "aac"]
            args += ["-movflags", "+faststart", str(path)]
            subprocess.run(args, check=True, capture_output=True, timeout=30, shell=False)

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="case-", dir=self.root)
        self.work = Path(self.temp.name).resolve()
        self.addCleanup(self.temp.cleanup)

    def module(self):
        return importlib.import_module("clip_skill.rendering")

    def project(self, source=None):
        source = source or self.source
        return {"source": {"path": str(source), "credit": "Synthetic source", "title": "Fixture"}}

    def candidate(self):
        return {"id": "moment-01", "start": 0.25, "end": 1.25,
                "hook": "Literal 100%: don't [eval] \\u00e9", "title": "Test"}

    def test_original_render_is_unadorned_preserves_dimensions_and_writes_proof(self):
        rendering = self.module()
        destination = self.work / "render 'é space"
        destination.mkdir()
        with mock.patch.object(rendering, "_default_font", side_effect=AssertionError("font unnecessary")):
            result = rendering.render(self.project(), self.candidate(), destination,
                                      preset="original", width=180, height=320, fps=12, threads=2)
        output = Path(result["output"])
        self.assertTrue(output.is_absolute())
        self.assertEqual(output, destination / "video.mp4")
        self.assertTrue(result["verification"]["ok"])
        self.assertEqual((result["verification"]["probe"]["width"],
                          result["verification"]["probe"]["height"]), (160, 90))
        self.assertTrue(result["verification"]["audio"]["present"])
        self.assertEqual(result["settings"]["preset"], "original")
        self.assertIsNone(result["settings"]["font"])
        self.assertEqual((destination / "hook.txt").read_text(encoding="utf-8"), self.candidate()["hook"])
        self.assertEqual((destination / "credit.txt").read_text(encoding="utf-8"), "Synthetic source")
        self.assertFalse((destination / "font.ttf").exists())
        self.assertFalse((destination / "captions.srt").exists())
        log = (destination / "render.log").read_text(encoding="utf-8")
        self.assertIn("libx264", log)
        self.assertNotIn("drawtext", log)
        self.assertEqual(json.loads((destination / "verification.json").read_text()), result["verification"])
        json.dumps(result, allow_nan=False)

    def test_portrait_keeps_full_frame_and_literal_fitted_text_with_no_audio(self):
        from PIL import Image, ImageFont
        import io
        rendering = self.module()
        source = self.work / "framed.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
                        "-f", "lavfi", "-i", "color=c=yellow:s=160x90:r=12:d=2,"
                        "drawbox=x=0:y=0:w=12:h=ih:color=red:t=fill,"
                        "drawbox=x=iw-12:y=0:w=12:h=ih:color=blue:t=fill,"
                        "drawbox=x=0:y=ih-10:w=iw:h=10:color=lime:t=fill",
                        "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p", str(source)],
                       check=True, capture_output=True, shell=False, timeout=30)
        candidate = self.candidate()
        candidate["hook"] = "Literal %{eif:7*7:d} 100%: ' \\" + ' " [x]; comma, café' + "\nKeep every word"
        punctuation = ": [x]; comma," if os.name != "nt" else " [x]; comma,"
        destination = self.work / ("portrait 'é space" + punctuation)
        source_font = Path(rendering.doctor()["checks"]["font"]["path"])
        strange_font = self.work / "font 'é space.ttf"
        shutil.copyfile(source_font, strange_font)
        result = rendering.render(self.project(source), candidate, destination,
                                  width=180, height=320, fps=12, font=strange_font)
        self.assertFalse(result["verification"]["audio"]["present"])
        self.assertEqual(result["verification"]["probe"]["sar"], "1:1")
        self.assertEqual((result["settings"]["width"], result["settings"]["height"]), (180, 320))
        self.assertEqual((destination / "hook.txt").read_text(encoding="utf-8"), candidate["hook"])
        self.assertEqual((destination / "font.ttf").read_bytes(), source_font.read_bytes())
        layout = result["settings"]["layout"]
        self.assertEqual(layout["source_framing"], "full_frame")
        foreground = layout["foreground"]
        self.assertAlmostEqual(foreground["width"] / foreground["height"], 160 / 90, delta=0.03)
        self.assertLessEqual(layout["hook"]["y"] + layout["hook"]["height"], foreground["y"])
        self.assertGreaterEqual(layout["credit"]["y"], foreground["y"] + foreground["height"])
        for name in ("hook", "credit"):
            fit = layout[name]
            font = ImageFont.truetype(str(destination / "font.ttf"), fit["font_size"])
            self.assertLessEqual(fit["height"], fit["max_height"])
            fitted_text = (destination / f"{name}-layout.txt").read_text(encoding="utf-8")
            original_text = candidate["hook"] if name == "hook" else self.project(source)["source"]["credit"]
            self.assertEqual("".join(fitted_text.split()), "".join(original_text.split()))
            for line in fitted_text.splitlines():
                self.assertLessEqual(font.getlength(line), fit["max_width"])
        command = json.loads((destination / "render.log").read_text().splitlines()[0].split(": ", 1)[1])
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("expansion=none", graph)
        self.assertIn("fontfile=font.ttf", graph)
        self.assertIn("textfile=hook-layout.txt", graph)
        self.assertNotIn(candidate["hook"], graph)
        self.assertNotIn(str(destination), graph)
        self.assertNotIn(str(strange_font), graph)
        self.assertLess(graph.index("fps="), graph.index("boxblur="))
        self.assertNotIn("crop", graph.split("[fgsrc]", 1)[1].split("[fg]", 1)[0])
        decoded = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-i", result["output"],
                                  "-frames:v", "1", "-f", "image2pipe", "-vcodec", "ppm", "-"],
                                 check=True, capture_output=True, timeout=30, shell=False)
        frame = Image.open(io.BytesIO(decoded.stdout)).convert("RGB")
        x, y, w, h = (foreground[k] for k in ("x", "y", "width", "height"))
        left, right, bottom = frame.getpixel((x + 4, y + h // 2)), frame.getpixel((x + w - 5, y + h // 2)), frame.getpixel((x + w // 2, y + h - 4))
        self.assertGreater(left[0], 150, left)
        self.assertGreater(right[2], 150, right)
        self.assertGreater(bottom[1], 150, bottom)
        self.assertLess(left[2], 80, left)
        self.assertLess(right[0], 80, right)

    def test_transcript_sidecar_is_clipped_relative_and_loaded_only_when_present(self):
        rendering = self.module()
        project_dir = self.work / "project é ' punctuation"
        project_dir.mkdir()
        segments = [{"start": 0.1, "end": 0.5, "text": "first"},
                    {"start": 0.75, "end": 1.8, "text": "last"}]
        (project_dir / "transcript.json").write_text(json.dumps(segments), encoding="utf-8")
        target = project_dir / "renders" / "moment-unique"
        result = rendering.render(self.project(), self.candidate(), target, preset="original", fps=12)
        sidecar = (target / "captions.srt").read_text(encoding="utf-8")
        self.assertIn("00:00:00,000 --> 00:00:00,250", sidecar)
        self.assertIn("00:00:00,500 --> 00:00:01,000", sidecar)
        self.assertIn("first", sidecar)
        self.assertIn("last", sidecar)
        self.assertEqual(result["settings"]["captions"]["sidecar"], "captions.srt")
        self.assertFalse(result["settings"]["captions"]["burned_in"])
        import builtins
        original_import = builtins.__import__
        def guard(name, *args, **kwargs):
            if "captions" in name:
                raise AssertionError("captions should be imported lazily")
            return original_import(name, *args, **kwargs)
        with mock.patch("builtins.__import__", side_effect=guard):
            result = rendering.render(self.project(), self.candidate(), self.work / "without-transcript",
                                      preset="original", fps=12)
        self.assertIsNone(result["settings"]["captions"]["sidecar"])

    def test_render_validates_times_and_numeric_options_before_creating_assets(self):
        rendering = self.module()
        invalid = [({"start": -1}, {}), ({"start": float("nan")}, {}),
                   ({"start": True}, {}), ({"end": float("inf")}, {}),
                   ({"end": 0.25}, {}), ({"end": 20}, {}),
                   ({}, {"fps": "12,scale=1:1"}), ({}, {"fps": 0}),
                   ({}, {"threads": 0}), ({}, {"threads": 1.5}),
                   ({}, {"timeout": 0}), ({}, {"width": 181}),
                   ({}, {"height": 0}), ({}, {"width": True})]
        for index, (changes, options) in enumerate(invalid):
            candidate = {**self.candidate(), **changes}
            target = self.work / f"invalid-{index}"
            with self.subTest(changes=changes, options=options):
                with self.assertRaises(ValueError):
                    rendering.render(self.project(), candidate, target, width=options.pop("width", 180),
                                     height=options.pop("height", 320), **options)
                self.assertFalse(target.exists(), "Invalid options must fail before any assets are created")

    def test_preview_extracts_three_exact_source_times_without_mp4_or_overwrite(self):
        from PIL import Image
        rendering = self.module()
        target = self.work / "previews 'é space"
        first = rendering.preview(self.project(), self.candidate(), target)
        second = rendering.preview(self.project(), self.candidate(), target)
        self.assertEqual(first["source_times"], [0.35, 0.75, 1.15])
        self.assertEqual(len(first["files"]), 3)
        self.assertEqual(first["visual_review"], "not_performed")
        self.assertEqual(set(first["files"]) & set(second["files"]), set())
        for result in (first, second):
            for filename, moment in zip(result["files"], result["source_times"]):
                path = Path(filename)
                self.assertEqual(path.suffix, ".jpg")
                self.assertTrue(path.is_absolute())
                with Image.open(path) as image:
                    self.assertEqual(image.size, (160, 90))
                    image.verify()
                self.assertGreaterEqual(moment, self.candidate()["start"])
                self.assertLess(moment, self.candidate()["end"])
            for command in result["commands"]:
                self.assertLess(command.index("-i"), command.index("-ss"))
                self.assertEqual(command[command.index("-frames:v") + 1], "1")
        self.assertFalse(list(target.glob("*.mp4")))

    def test_full_decode_rejects_truncated_media_even_when_metadata_is_readable(self):
        rendering = self.module()
        truncated = self.work / "truncated.mp4"
        data = self.source.read_bytes()
        truncated.write_bytes(data[:len(data) * 2 // 3])
        self.assertAlmostEqual(rendering.probe(truncated)["duration"], 2, delta=0.1)
        with self.assertRaisesRegex((ValueError, RuntimeError), "(?i)(decode|shorter|corrupt|invalid)"):
            rendering.verify_video(truncated)
        for name, content in (("malformed.mp4", b"not a video"), ("empty.mp4", b"")):
            path = self.work / name
            path.write_bytes(content)
            with self.subTest(name=name):
                with self.assertRaises((ValueError, RuntimeError)):
                    rendering.verify_video(path)

    def test_failed_render_keeps_real_logs_and_failed_verification(self):
        rendering = self.module()
        truncated = self.work / "truncated.mp4"
        data = self.source.read_bytes()
        truncated.write_bytes(data[:len(data) * 2 // 3])
        target = self.work / "failed"
        candidate = {**self.candidate(), "start": 0.0, "end": 2.0}
        with self.assertRaises((ValueError, RuntimeError)):
            rendering.render(self.project(truncated), candidate, target, preset="original", fps=12)
        log = (target / "render.log").read_text(encoding="utf-8")
        self.assertIn("argv (JSON; shell=False)", log)
        self.assertTrue("corrupt" in log.lower() or "error" in log.lower() or "invalid" in log.lower(), log)
        failure = json.loads((target / "verification.json").read_text(encoding="utf-8"))
        self.assertFalse(failure["ok"])
        self.assertEqual(failure["visual_review"], "not_performed")
        self.assertTrue(failure["error"])

    def test_render_rejects_hidden_control_text_instead_of_silent_truncation(self):
        rendering = self.module()
        for index, text in enumerate(("visible\x00hidden", "visible\x1b[31mhidden")):
            candidate = {**self.candidate(), "hook": text}
            target = self.work / f"control-{index}"
            with self.subTest(text=repr(text)):
                with self.assertRaisesRegex(ValueError, "(?i)(control|text)"):
                    rendering.render(self.project(), candidate, target, width=180, height=320, fps=12)
                self.assertFalse(target.exists())

    def test_default_font_fallback_renders_audio_and_missing_font_fails_before_assets(self):
        rendering = self.module()
        actual_font = Path(rendering.doctor()["checks"]["font"]["path"])
        with mock.patch.object(rendering, "_font_candidates", return_value=[self.work / "absent.ttf", actual_font]):
            result = rendering.render(self.project(), self.candidate(), self.work / "fallback",
                                      width=180, height=320, fps=12)
        self.assertTrue(result["verification"]["audio"]["present"])
        self.assertEqual(result["settings"]["font"], "font.ttf")
        target = self.work / "no-font"
        with mock.patch.object(rendering, "_default_font", return_value=None):
            with self.assertRaisesRegex(ValueError, "--font"):
                rendering.render(self.project(), self.candidate(), target, width=180, height=320, fps=12)
        self.assertFalse(target.exists())

    def rotated_source(self, angle=90):
        rotated = self.work / f"rotated-{angle}.mp4"
        help_text = subprocess.run(["ffmpeg", "-hide_banner", "-h", "full"], capture_output=True,
                                   text=True, check=True, timeout=30, shell=False).stdout
        args = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-n"]
        if "-display_rotation" in help_text:
            args += ["-display_rotation:v:0", "90", "-i", str(self.silent), "-c", "copy"]
        else:
            args += ["-i", str(self.silent), "-c", "copy", "-metadata:s:v:0", "rotate=90"]
        subprocess.run(args + [str(rotated)], check=True, capture_output=True, timeout=30, shell=False)
        metadata = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(rotated)],
                                             check=True, capture_output=True, text=True, timeout=30, shell=False).stdout)
        rotations = [item.get("rotation") for item in metadata["streams"][0].get("side_data_list", [])]
        self.assertIn(90, rotations, "Fixture must carry a real display rotation")
        return rotated

    def test_original_retains_pixel_dimensions_and_display_rotation(self):
        rendering = self.module()
        rotated = self.rotated_source()
        result = rendering.render(self.project(rotated), self.candidate(), self.work / "original-rotated",
                                  preset="original", fps=12)
        info = result["verification"]["probe"]
        self.assertEqual((info["width"], info["height"]), (160, 90))
        self.assertEqual(info["rotation"], 90)

    def test_portrait_respects_source_display_rotation_without_distorting_frame(self):
        rendering = self.module()
        rotated = self.rotated_source()
        result = rendering.render(self.project(rotated), self.candidate(), self.work / "rotated-output",
                                  width=180, height=320, fps=12)
        foreground = result["settings"]["layout"]["foreground"]
        self.assertAlmostEqual(foreground["width"] / foreground["height"], 90 / 160, delta=0.03)
        self.assertEqual(result["settings"]["layout"]["source_framing"], "full_frame")

    def test_render_refuses_existing_video_or_assets_before_writing_anything(self):
        rendering = self.module()
        for name in ("video.mp4", "render.log", "hook.txt", "credit.txt", "font.ttf",
                     "hook-layout.txt", "credit-layout.txt", "captions.srt", "verification.json"):
            with self.subTest(name=name):
                target = self.work / name.replace(".", "-")
                target.mkdir()
                asset = target / name
                asset.write_bytes(b"preserve sentinel")
                with self.assertRaisesRegex(FileExistsError, "(?i)(exist|overwrite)"):
                    rendering.render(self.project(), self.candidate(), target, preset="original", fps=12)
                self.assertEqual(asset.read_bytes(), b"preserve sentinel")
                self.assertEqual(list(target.iterdir()), [asset])

    def test_verification_decodes_complete_media_and_measures_audio_honestly(self):
        rendering = self.module()
        result = rendering.verify_video(self.source, expected_duration=2, expected_width=160,
                                        expected_height=90, expected_fps=12, expected_audio=True)
        json.dumps(result, allow_nan=False)
        self.assertTrue(result["ok"])
        self.assertTrue(result["checks"]["full_decode"]["ok"])
        self.assertEqual(result["decode"]["returncode"], 0)
        self.assertGreaterEqual(result["decode"]["frames"], 24)
        self.assertIn("-xerror", result["decode"]["command"])
        self.assertIn("explode", result["decode"]["command"])
        self.assertNotIn("-t", result["decode"]["command"])
        self.assertLess(result["audio"]["max_volume_db"], 0)
        self.assertLess(result["audio"]["mean_volume_db"], result["audio"]["max_volume_db"])
        self.assertIn("mean_volume", result["decode"]["stderr"])
        self.assertEqual(result["visual_review"], "not_performed")
        self.assertEqual(result["audio_listening_review"], "not_performed")
        silent = rendering.verify_video(self.silent, expected_audio=False)
        self.assertFalse(silent["audio"]["present"])
        self.assertIsNone(silent["audio"]["mean_volume_db"])
        for requirement in ({"expected_duration": 9}, {"expected_width": 999},
                            {"expected_height": 999}, {"expected_fps": 99},
                            {"expected_audio": False}, {"expected_duration": float("nan")}):
            with self.subTest(requirement=requirement):
                with self.assertRaises((ValueError, RuntimeError)):
                    rendering.verify_video(self.source, **requirement)

    def test_doctor_detects_unrunnable_ffprobe_and_reports_font_free_original(self):
        rendering = self.module()
        actual_run = rendering.subprocess.run
        def broken_probe(args, *positional, **options):
            if Path(args[0]).stem == "ffprobe" and "-version" in args:
                return subprocess.CompletedProcess(args, 42, stdout="", stderr="broken ffprobe executable")
            return actual_run(args, *positional, **options)
        with mock.patch.object(rendering.subprocess, "run", side_effect=broken_probe):
            report = rendering.doctor()
        self.assertFalse(report["ok"])
        self.assertFalse(report["checks"]["ffprobe"]["ok"])
        self.assertIn("broken ffprobe", report["checks"]["ffprobe"]["message"])
        with mock.patch.object(rendering, "_default_font", return_value=None):
            report = rendering.doctor()
        self.assertFalse(report["ok"])
        self.assertIn("--font", report["checks"]["font"]["message"])
        self.assertTrue(report["presets"]["original"])
        self.assertFalse(report["presets"]["portrait"])

    def test_doctor_reports_real_capabilities_and_actionable_missing_tools(self):
        rendering = self.module()
        report = rendering.doctor()
        json.dumps(report, allow_nan=False)
        self.assertTrue(report["ok"], report)
        for name in ("ffmpeg", "ffprobe", "libx264", "drawtext", "Pillow", "font"):
            self.assertTrue(report["checks"][name]["ok"], name)
        self.assertTrue(Path(report["checks"]["font"]["path"]).is_file())
        self.assertFalse(report["checks"]["downloader"]["required"])
        with mock.patch.object(rendering.shutil, "which", return_value=None):
            unavailable = rendering.doctor()
        self.assertFalse(unavailable["ok"])
        self.assertIn("PATH", unavailable["checks"]["ffmpeg"]["message"])

    def test_portrait_rejects_arbitrary_rotation_before_writing_assets(self):
        rendering = self.module()
        info = rendering.probe(self.source)
        info['rotation'] = 45.0
        destination = self.work / 'unsupported-rotation'
        with mock.patch.object(rendering, 'probe', return_value=info), \
                mock.patch.object(rendering, '_portrait_assets', side_effect=AssertionError('rotation must be validated before layout')):
            with self.assertRaisesRegex(ValueError, '(?i)rotation'):
                rendering.render(self.project(), self.candidate(), destination, width=180, height=320)
        self.assertFalse(destination.exists())

    def test_selected_non_attachment_stream_is_used_for_media_operations(self):
        rendering = self.module()
        source = self.work / "cover-first.mkv"
        subprocess.run([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-n",
            "-f", "lavfi", "-i", "color=c=red:s=192x128:r=12:d=2",
            "-i", str(self.source), "-map", "1:a:0", "-map", "0:v:0", "-map", "1:v:0",
            "-c:a", "copy", "-c:v", "libx264", "-threads", "2", str(source),
        ], check=True, capture_output=True, timeout=30, shell=False)
        actual_run = rendering.subprocess.run

        def cover_first_probe(args, *positional, **options):
            result = actual_run(args, *positional, **options)
            if Path(args[0]).stem == "ffprobe" and args[-1] == str(source):
                data = json.loads(result.stdout)
                self.assertEqual([s["codec_type"] for s in data["streams"]],
                                 ["audio", "video", "video"])
                # Control only ffprobe's attachment flag: real muxers may move
                # cover art last. All FFmpeg mapping/decoding remains real.
                data["streams"][1]["disposition"]["attached_pic"] = 1
                result.stdout = json.dumps(data)
            return result

        with mock.patch.object(rendering.subprocess, "run", side_effect=cover_first_probe):
            with self.subTest(operation="probe"):
                info = rendering.probe(source)
                self.assertEqual((info["width"], info["height"]), (160, 90))
                self.assertEqual(info.get("video_stream_index"), 2)
            for preset in ("original", "portrait"):
                with self.subTest(operation=preset):
                    target = self.work / preset
                    result = rendering.render(self.project(source), self.candidate(), target,
                                              preset=preset, width=180, height=320, fps=12)
                    self.assertTrue(result["verification"]["ok"])
                    command = json.loads((target / "render.log").read_text().splitlines()[0].split(": ", 1)[1])
                    if preset == "original":
                        self.assertEqual(command[command.index("-map") + 1], "0:2")
                    else:
                        self.assertTrue(command[command.index("-filter_complex") + 1].startswith("[0:2]"))
            with self.subTest(operation="verify"):
                result = rendering.verify_video(source, expected_duration=2, expected_width=160,
                                                expected_height=90, expected_fps=12, expected_audio=True)
                command = result["decode"]["command"]
                self.assertEqual(command[command.index("-map") + 1], "0:2")
                self.assertGreaterEqual(result["decode"]["frames"], 24)

    def test_probe_rejects_invalid_selected_video_stream_indices(self):
        rendering = self.module()
        metadata = json.loads(subprocess.run([
            "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(self.source),
        ], check=True, capture_output=True, text=True, timeout=30, shell=False).stdout)
        for index in (None, -1, True, 1.5, "0,split=2[unexpected]"):
            with self.subTest(index=index):
                metadata["streams"][0]["index"] = index
                response = subprocess.CompletedProcess([], 0, stdout=json.dumps(metadata), stderr="")
                with mock.patch.object(rendering.subprocess, "run", return_value=response):
                    with self.assertRaisesRegex(ValueError, "(?i)stream.*index"):
                        rendering.probe(self.source)

    def test_probe_reports_real_video_and_audio(self):
        rendering = self.module()
        info = rendering.probe(self.source)
        self.assertAlmostEqual(info["duration"], 2, delta=0.1)
        self.assertEqual((info["width"], info["height"]), (160, 90))
        self.assertTrue(info["has_audio"])
        self.assertEqual(info["video_codec"], "h264")
        self.assertEqual(info["audio_codec"], "aac")
        self.assertAlmostEqual(info["frame_rate"], 12)
        self.assertEqual(info["sar"], "1:1")
        silent = rendering.probe(self.silent)
        self.assertFalse(silent["has_audio"])
        self.assertIsNone(silent["audio_codec"])
        for bad in (self.work / "missing.mp4", self.work / "garbage.mp4"):
            if bad.name == "garbage.mp4":
                bad.write_text("not video", encoding="utf-8")
            with self.subTest(path=bad.name):
                with self.assertRaisesRegex((ValueError, RuntimeError), "(?i)(missing|file|probe|video)"):
                    rendering.probe(bad)
