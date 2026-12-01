"""Local, subprocess-only media rendering and technical verification.

Source text is data, never commands. Public operations do not access the network.
"""
from __future__ import annotations

from fractions import Fraction
import json
import math
from pathlib import Path
import re
import shutil
import subprocess


def _executable(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"{name} not found on PATH; install FFmpeg locally and run doctor")
    return found


def _positive(value, label: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a finite positive number, not boolean")
    try:
        number = float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{label} must be a finite positive number") from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{label} must be a finite positive number")
    return number

def _font_candidates():
    """Return common bold fonts without depending on one OS or font family."""
    import os
    import sys
    candidates = []
    if sys.platform == "win32":
        root = Path(os.environ.get("WINDIR", r"C:\\Windows")) / "Fonts"
        candidates.extend([root / "arialbd.ttf", root / "segoeuib.ttf", root / "calibrib.ttf"])
    elif sys.platform == "darwin":
        candidates.extend([Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
                           Path("/System/Library/Fonts/Supplemental/Verdana Bold.ttf"),
                           Path("/System/Library/Fonts/Supplemental/Arial.ttf")])
    candidates.extend([Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                       Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
                       Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
                       Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
                       Path("/Library/Fonts/Arial Bold.ttf")])
    return candidates


def _usable_font(path):
    if not path or not Path(path).is_file():
        return False
    try:
        from PIL import ImageFont
        ImageFont.truetype(str(path), 16)
        return True
    except (ImportError, OSError, ValueError):
        return False


def _default_font():
    for candidate in _font_candidates():
        if _usable_font(candidate):
            return Path(candidate).resolve()
    # Fontconfig is common on Linux and can resolve distro-specific locations.
    fc_match = shutil.which("fc-match")
    if fc_match:
        try:
            result = subprocess.run([fc_match, "-f", "%{file}", "sans-serif:style=Bold"],
                                    capture_output=True, text=True, timeout=5, shell=False)
            if result.returncode == 0 and _usable_font(result.stdout.strip()):
                return Path(result.stdout.strip()).resolve()
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None


def _command_output(command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=15, shell=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc), ""
    return result.returncode == 0, result.stderr.strip() or result.stdout.strip(), result.stdout


def doctor() -> dict:
    """Report local render capabilities; downloader is optional."""
    checks = {}
    executables = {}
    for tool in ("ffmpeg", "ffprobe"):
        found = shutil.which(tool)
        executables[tool] = found
        if found:
            runnable, message, output = _command_output([found, "-version"])
            checks[tool] = {"ok": runnable, "path": found,
                            "message": (output.splitlines()[0] if output else f"{tool} available")
                                       if runnable else f"{tool} cannot run: {message}"}
        else:
            checks[tool] = {"ok": False, "path": None,
                            "message": f"{tool} not found on PATH; install FFmpeg locally"}
    checks["libx264"] = {"ok": False, "message": "FFmpeg unavailable"}
    checks["drawtext"] = {"ok": False, "message": "FFmpeg unavailable"}
    if executables["ffmpeg"]:
        ok, message, output = _command_output([executables["ffmpeg"], "-hide_banner", "-encoders"])
        checks["libx264"] = {"ok": ok and "libx264" in output,
                             "message": "libx264 encoder available" if ok and "libx264" in output
                                        else message or "FFmpeg was built without libx264"}
        ok, message, output = _command_output([executables["ffmpeg"], "-hide_banner", "-filters"])
        checks["drawtext"] = {"ok": ok and " drawtext " in output,
                              "message": "drawtext filter available" if ok and " drawtext " in output
                                         else message or "FFmpeg was built without drawtext"}
    try:
        import PIL
        checks["Pillow"] = {"ok": True, "version": getattr(PIL, "__version__", "unknown")}
    except ImportError:
        checks["Pillow"] = {"ok": False, "message": "Pillow not installed in this Python"}
    font = _default_font()
    checks["font"] = {"ok": font is not None, "path": str(font) if font else None,
                       "message": "usable bold font found" if font else
                                  "No usable bold font found; use --font to provide one"}
    checks["downloader"] = {"ok": True, "required": False,
                            "message": "yt-dlp is optional for local files"}
    blocking = ("ffmpeg", "ffprobe", "libx264", "drawtext", "Pillow", "font")
    portrait_ok = all(checks[name]["ok"] for name in blocking)
    original_ok = all(checks[name]["ok"] for name in ("ffmpeg", "ffprobe", "libx264"))
    return {"ok": portrait_ok, "checks": checks,
            "presets": {"portrait": portrait_ok, "original": original_ok}}


def probe(path: Path) -> dict:
    """Read video stream metadata, rejecting missing or invalid media."""
    path = Path(path).expanduser().resolve()
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"Video file missing or empty: {path}")
    args = [_executable("ffprobe"), "-v", "error", "-threads", "2",
            "-show_streams", "-show_format", "-of", "json", str(path)]
    try:
        result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=30, shell=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"ffprobe timed out for {path}") from exc
    if result.returncode:
        raise ValueError(f"ffprobe could not read video {path}: {result.stderr[-3000:]}")
    try:
        data = json.loads(result.stdout)
        streams = data.get("streams", [])
        video = next(s for s in streams if s.get("codec_type") == "video"
                     and not s.get("disposition", {}).get("attached_pic"))
        video_stream_index = video["index"]
        if isinstance(video_stream_index, bool) or not isinstance(video_stream_index, int) or video_stream_index < 0:
            raise ValueError("Video stream index must be a nonnegative integer")
        audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
        duration = _positive(video.get("duration") or data.get("format", {}).get("duration"),
                             "Video duration")
        width, height = int(video["width"]), int(video["height"])
        if width <= 0 or height <= 0:
            raise ValueError("Video dimensions must be nonzero")
        rate = video.get("avg_frame_rate") or video.get("r_frame_rate")
        frame_rate = _positive(Fraction(rate), "Video frame rate")
    except (ValueError, KeyError, TypeError, StopIteration, ZeroDivisionError) as exc:
        raise ValueError(f"No playable nonzero video stream in {path}: {exc}") from exc
    rotation = next((item.get("rotation") for item in video.get("side_data_list", [])
                     if item.get("rotation") is not None), video.get("tags", {}).get("rotate", 0))
    try:
        rotation = float(rotation) % 360
        if not math.isfinite(rotation):
            raise ValueError("rotation must be finite")
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid video display rotation in {path}") from exc
    return {"duration": duration, "width": width, "height": height,
            "video_stream_index": video_stream_index,
            "has_audio": audio is not None, "video_codec": video.get("codec_name"),
            "audio_codec": audio.get("codec_name") if audio else None,
            "frame_rate": frame_rate, "sar": video.get("sample_aspect_ratio") or "1:1",
            "rotation": rotation}


def _write_text(path: Path, text: str):
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _run_logged(args, output_dir, timeout):
    log_path = output_dir / "render.log"
    with log_path.open("x", encoding="utf-8", newline="\n") as log:
        log.write("argv (JSON; shell=False): " + json.dumps(args, ensure_ascii=False) + "\n")
        log.flush()
        try:
            result = subprocess.run(args, cwd=output_dir, stdout=log, stderr=log,
                                    timeout=timeout, shell=False)
        except subprocess.TimeoutExpired as exc:
            log.write(f"\nRender timed out after {timeout}s; partial assets retained.\n")
            raise RuntimeError(f"Render timed out; inspect {log_path}") from exc
        if result.returncode:
            raise RuntimeError(f"FFmpeg render failed (exit {result.returncode}); inspect {log_path}")


def _wrap_lines(text, face, max_width):
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            proposed = f"{line} {word}" if line else word
            if face.getlength(proposed) <= max_width:
                line = proposed
                continue
            if line:
                lines.append(line)
                line = ""
            # Long URLs and words must wrap too; no characters are discarded.
            for character in word:
                if face.getlength(line + character) > max_width:
                    if not line:
                        return None
                    lines.append(line)
                    line = character
                else:
                    line += character
        lines.append(line)
    return lines


def _fit_text(text, font_path, max_width, max_height, preferred_size, top):
    from PIL import Image, ImageDraw, ImageFont
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    for size in range(max(1, preferred_size), 0, -1):
        face = ImageFont.truetype(str(font_path), size)
        spacing = max(1, size // 5)
        border = max(1, size // 24)
        lines = _wrap_lines(text, face, max_width - 2 * border)
        if lines is None:
            continue
        wrapped = "\n".join(lines)
        bounds = draw.multiline_textbbox((0, 0), wrapped, font=face, spacing=spacing,
                                         stroke_width=border)
        ascent, descent = face.getmetrics()
        measured_width = max(0, bounds[2] - bounds[0])
        measured_height = max(bounds[3] - bounds[1], len(lines) * (ascent + descent)
                              + spacing * (len(lines) - 1)) + 2 * border if text else 0
        if measured_width <= max_width and measured_height <= max_height:
            return wrapped, {"font_size": size, "line_spacing": spacing, "border": border,
                             "width": measured_width, "height": measured_height,
                             "max_width": max_width, "max_height": max_height,
                             "y": top + (max_height - measured_height) // 2}
    raise ValueError("Text cannot fit without clipping; shorten the hook/credit or enlarge the canvas")


def _portrait_assets(output_dir, info, hook, credit, font_path, width, height, fps):
    region_y = int(height * 0.22)
    region_height = int(height * 0.56) // 2 * 2
    try:
        sar = float(Fraction(info["sar"].replace(":", "/")))
        if sar <= 0 or not math.isfinite(sar):
            sar = 1.0
    except (ValueError, ZeroDivisionError):
        sar = 1.0
    aspect = info["width"] * sar / info["height"]
    if math.isclose(info.get("rotation", 0) % 180, 90, abs_tol=0.1):
        aspect = 1 / aspect
    foreground_width = min(width, int(region_height * aspect)) // 2 * 2
    foreground_height = min(region_height, int(width / aspect)) // 2 * 2
    foreground_width, foreground_height = max(2, foreground_width), max(2, foreground_height)
    foreground = {"x": (width - foreground_width) // 2,
                  "y": region_y + (region_height - foreground_height) // 2,
                  "width": foreground_width, "height": foreground_height}
    hook_text, hook_fit = _fit_text(hook, font_path, int(width * 0.9), int(height * 0.17),
                                   int(width * 0.072), int(height * 0.025))
    credit_text, credit_fit = _fit_text(credit, font_path, int(width * 0.9), int(height * 0.14),
                                       int(width * 0.04), int(height * 0.81))
    with font_path.open("rb") as source, (output_dir / "font.ttf").open("xb") as target:
        shutil.copyfileobj(source, target)
    _write_text(output_dir / "hook-layout.txt", hook_text)
    _write_text(output_dir / "credit-layout.txt", credit_text)
    bg_width = max(2, min(270, width // 2) // 2 * 2)
    bg_height = max(2, int(bg_width * height / width) // 2 * 2)
    blur = min(8, max(1, min(bg_width, bg_height) // 8))
    graph = (f"[0:{info['video_stream_index']}]fps={fps},split=2[bgsrc][fgsrc];"
             f"[bgsrc]scale={bg_width}:{bg_height},setsar=1,boxblur={blur}:1,"
             f"eq=brightness=-0.22:saturation=0.6,scale={width}:{height}[bg];"
             f"[fgsrc]scale={foreground_width}:{foreground_height},setsar=1[fg];"
             f"[bg][fg]overlay=x={foreground['x']}:y={foreground['y']}:shortest=1")
    for name, text, fit in (("hook", hook, hook_fit), ("credit", credit, credit_fit)):
        if text:
            graph += (f",drawtext=fontfile=font.ttf:textfile={name}-layout.txt:expansion=none:"
                      f"fontcolor=white:fontsize={fit['font_size']}:line_spacing={fit['line_spacing']}:"
                      f"borderw={fit['border']}:bordercolor=black:x=(w-text_w)/2:y={fit['y']}")
    graph += ",setsar=1[vout]"
    return graph, {"source_framing": "full_frame", "foreground": foreground,
                   "source_region": {"x": 0, "y": region_y, "width": width, "height": region_height},
                   "hook": hook_fit, "credit": credit_fit,
                   "background": {"width": bg_width, "height": bg_height}}


def _segment(candidate, info):
    try:
        if isinstance(candidate["start"], bool):
            raise ValueError("Candidate start must be numeric, not boolean")
        start = float(candidate["start"])
        end = _positive(candidate["end"], "Candidate end")
    except (TypeError, KeyError) as exc:
        raise ValueError("Candidate needs numeric start and end times") from exc
    if not math.isfinite(start) or start < 0 or end <= start or end > info["duration"] + 0.001:
        raise ValueError(f"Candidate times must satisfy 0 <= start < end <= {info['duration']}")
    return start, end


def render(project: dict, candidate: dict, output_dir: Path, *, preset="portrait", font=None,
           width=1080, height=1920, fps=30, threads=2, timeout=900) -> dict:
    """Render one explicitly chosen candidate; never select candidates here."""
    if preset not in ("portrait", "original"):
        raise ValueError("Preset must be portrait or original")
    source = Path(project["source"]["path"]).expanduser().resolve()
    info = probe(source)
    if preset == "portrait":
        rotation = info.get("rotation", 0) % 360
        if not any(math.isclose(rotation, angle, abs_tol=0.1) for angle in (0, 90, 180, 270, 360)):
            raise ValueError("Portrait rotation must be a multiple of 90 degrees; normalize the source first")
    start, end = _segment(candidate, info)
    fps = _positive(fps, "Frame rate")
    timeout = _positive(timeout, "Render timeout")
    if isinstance(threads, bool) or not isinstance(threads, int) or threads < 1:
        raise ValueError("Threads must be a positive integer; 2 is recommended")
    if preset == "portrait":
        for name, value in (("width", width), ("height", height)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 32 or value % 2:
                raise ValueError(f"Portrait {name} must be an even integer >= 32")
    elif info["width"] % 2 or info["height"] % 2:
        raise ValueError("Original preset requires even source dimensions for H.264/yuv420p; "
                         "use portrait for an odd-sized source")
    hook, credit = str(candidate.get("hook", "")), str(project["source"].get("credit", ""))
    for label, text in (("hook", hook), ("credit", credit)):
        if any((ord(character) < 32 and character not in "\t\r\n") or ord(character) == 127
               for character in text):
            raise ValueError(f"{label} text contains unsupported control characters")
    chosen_font = None
    if preset == "portrait":
        chosen_font = Path(font).expanduser().resolve() if font is not None else _default_font()
        if not _usable_font(chosen_font):
            raise ValueError("No usable font available; supply --font with a TrueType/OpenType font")
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    for name in ("video.mp4", "render.log", "hook.txt", "credit.txt", "font.ttf",
                 "hook-layout.txt", "credit-layout.txt", "captions.srt", "verification.json"):
        asset = output_dir / name
        if asset.exists() or asset.is_symlink():
            raise FileExistsError(f"Refusing to overwrite existing render asset: {asset}")
    _write_text(output_dir / "hook.txt", hook)
    _write_text(output_dir / "credit.txt", credit)
    settings = {"preset": preset, "font": None,
                "width": width if preset == "portrait" else info["width"],
                "height": height if preset == "portrait" else info["height"],
                "fps": fps, "threads": threads,
                "start": start, "end": end, "has_audio": info["has_audio"],
                "video_codec": "libx264", "audio_codec": "aac" if info["has_audio"] else None}
    args = [_executable("ffmpeg"), "-nostdin", "-hide_banner", "-n", "-xerror",
            "-err_detect", "explode", "-threads", str(threads), "-ss", str(start)]
    if preset == "original":
        args += ["-noautorotate"]
    args += ["-i", str(source), "-t", str(end - start),
             "-filter_threads", str(threads), "-filter_complex_threads", str(threads)]
    if preset == "portrait":
        graph, layout = _portrait_assets(output_dir, info, hook, credit, chosen_font, width, height, fps)
        settings.update({"font": "font.ttf", "layout": layout})
        args += ["-filter_complex", graph, "-map", "[vout]"]
    else:
        args += ["-map", f"0:{info['video_stream_index']}", "-vf", f"fps={fps},setsar=1"]
    args += ["-c:v", "libx264", "-threads", str(threads), "-preset", "veryfast", "-crf", "20",
             "-pix_fmt", "yuv420p"]
    if info["has_audio"]:
        args += ["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k"]
    else:
        args += ["-an"]
    sidecar = None
    # The contract locates renders at PROJECT/renders/UNIQUE; core is not imported.
    # A directory hint supports callers staging a render outside that structure.
    project_root = project.get("_project_dir") or project.get("project_dir")
    if project_root is None and output_dir.parent.name == "renders":
        project_root = output_dir.parent.parent
    transcript = Path(project_root) / "transcript.json" if project_root is not None else None
    if transcript is not None and transcript.is_file():
        from .captions import clip_srt
        segments = json.loads(transcript.read_text(encoding="utf-8"))
        text = clip_srt(segments, start, end)
        if text:
            _write_text(output_dir / "captions.srt", text)
            sidecar = "captions.srt"
    settings["captions"] = {"sidecar": sidecar, "burned_in": False,
                             "source_embedded": "preserved in full uncropped foreground"}
    args += ["-sn", "-dn", "-map_metadata", "-1", "-movflags", "+faststart", "video.mp4"]
    output = output_dir / "video.mp4"
    phase = "render"
    try:
        _run_logged(args, output_dir, timeout)
        phase = "verification"
        verification = verify_video(output, expected_duration=end - start,
                                    expected_width=settings["width"], expected_height=settings["height"],
                                    expected_fps=fps, expected_audio=info["has_audio"],
                                    timeout=min(timeout, 300))
    except (ValueError, RuntimeError, OSError) as exc:
        failure = {"ok": False, "phase": phase, "error": str(exc), "checks": {},
                   "visual_review": "not_performed", "audio_listening_review": "not_performed",
                   "notice": "Failed/partial output is not verified. Retained assets are diagnostic only."}
        _write_text(output_dir / "verification.json", json.dumps(failure, ensure_ascii=False,
                                                                indent=2, allow_nan=False) + "\n")
        with (output_dir / "render.log").open("a", encoding="utf-8") as log:
            log.write(f"\n{phase} failed: {exc}\n")
        raise
    _write_text(output_dir / "verification.json", json.dumps(verification, ensure_ascii=False,
                                                            indent=2, allow_nan=False) + "\n")
    return {"output": str(output), "settings": settings, "verification": verification}


def preview(project: dict, candidate: dict, output_dir: Path) -> dict:
    """Extract exact-seek source stills only, without implying they were reviewed."""
    import uuid
    source = Path(project["source"]["path"]).expanduser().resolve()
    info = probe(source)
    start, end = _segment(candidate, info)
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    times = [round(start + (end - start) * fraction, 9) for fraction in (0.1, 0.5, 0.9)]
    files, commands = [], []
    run_id = uuid.uuid4().hex
    log_path = output_dir / f"preview-{run_id}.log"
    with log_path.open("x", encoding="utf-8", newline="\n") as log:
        for index, moment in enumerate(times, 1):
            filename = f"preview-{run_id}-{index}.jpg"
            path = output_dir / filename
            if path.exists() or path.is_symlink():
                raise FileExistsError(f"Refusing to overwrite preview frame: {path}")
            args = [_executable("ffmpeg"), "-nostdin", "-hide_banner", "-n", "-threads", "2",
                    "-i", str(source), "-ss", f"{moment:.9f}", "-frames:v", "1", "-an", "-sn",
                    "-dn", "-filter_threads", "2", "-vf", "scale=w='min(640,iw)':h=-2,setsar=1",
                    "-threads", "2", "-q:v", "3", "-update", "1", filename]
            log.write("argv (JSON; shell=False): " + json.dumps(args, ensure_ascii=False) + "\n")
            log.flush()
            try:
                result = subprocess.run(args, cwd=output_dir, stdout=log, stderr=log,
                                        timeout=120, shell=False)
            except subprocess.TimeoutExpired as exc:
                log.write("\nPreview timed out; partial assets retained.\n")
                raise RuntimeError(f"Preview extraction timed out; inspect {log_path}") from exc
            if result.returncode or not path.is_file() or path.stat().st_size == 0:
                raise RuntimeError(f"Preview frame extraction failed; inspect {log_path}")
            files.append(str(path))
            commands.append(args)
    return {"files": files, "source_times": times, "commands": commands,
            "log": str(log_path), "visual_review": "not_performed",
            "notice": "Source JPEGs extracted at explicit seek times; extraction is not human viewing."}


def verify_video(path: Path, *, expected_duration=None, expected_width=None,
                 expected_height=None, expected_fps=None, expected_audio=None,
                 timeout=300) -> dict:
    """Decode the entire file and measure volume, not perceptual quality.

    No input/output duration limit or frame limit is used in the decode pass.
    A return value is success; missing, corrupt, or mismatched media raises.
    """
    info = probe(path)
    path = Path(path).expanduser().resolve()
    timeout = _positive(timeout, "Verification timeout")
    checks = {}
    tolerance = max(0.1, 2 / info["frame_rate"])
    for name, expected, actual, allowed in (
        ("duration", expected_duration, info["duration"], tolerance),
        ("width", expected_width, info["width"], 0),
        ("height", expected_height, info["height"], 0),
        ("fps", expected_fps, info["frame_rate"], 0.02),
    ):
        if expected is not None:
            number = _positive(expected, f"Expected {name}")
            if abs(actual - number) > allowed:
                raise ValueError(f"Video {name} mismatch: expected {number}, got {actual} "
                                 f"(tolerance {allowed})")
            checks[name] = {"ok": True, "expected": number, "actual": actual,
                            "tolerance": allowed}
    if expected_audio is not None:
        if not isinstance(expected_audio, bool):
            raise ValueError("expected_audio must be true, false, or None")
        if info["has_audio"] != expected_audio:
            raise ValueError(f"Video audio mismatch: expected {expected_audio}, "
                             f"got {info['has_audio']}")
        checks["audio_present"] = {"ok": True, "expected": expected_audio,
                                   "actual": info["has_audio"]}
    args = [_executable("ffmpeg"), "-nostdin", "-hide_banner", "-nostats", "-v", "info",
            "-xerror", "-err_detect", "explode", "-threads", "2", "-i", str(path),
            "-filter_threads", "2", "-filter_complex_threads", "2", "-map", f"0:{info['video_stream_index']}"]
    if info["has_audio"]:
        args += ["-map", "0:a:0", "-af", "volumedetect"]
    else:
        args += ["-an"]
    args += ["-sn", "-dn", "-threads", "2", "-fps_mode", "passthrough",
             "-progress", "pipe:1", "-f", "null", "-"]
    try:
        result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=timeout, shell=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Full decode verification timed out after {timeout}s for {path}") from exc
    if result.returncode:
        raise ValueError(f"Full decode failed for {path} (exit {result.returncode}): "
                         f"{result.stderr[-6000:]}")
    progress = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    frames = int(progress.get("frame", "0").strip())
    decoded_duration = float(progress.get("out_time_us", "0")) / 1_000_000
    if frames <= 0 or progress.get("progress") != "end":
        raise ValueError(f"Full decode did not finish with video frames for {path}")
    if decoded_duration + tolerance < info["duration"]:
        raise ValueError(f"Decoded media shorter than container duration for {path}: "
                         f"{decoded_duration} vs {info['duration']}")
    checks["full_decode"] = {"ok": True, "frames": frames,
                              "decoded_duration": decoded_duration,
                              "scope": "entire file; first non-attached-picture video and first audio stream"}
    audio = {"present": info["has_audio"], "mean_volume_db": None, "max_volume_db": None,
             "measurement": "not_applicable"}
    if info["has_audio"]:
        for name in ("mean_volume", "max_volume"):
            match = re.search(rf"{name}:\s*(-?inf|[-+]?\d+(?:\.\d+)?)\s*dB", result.stderr)
            if not match:
                raise ValueError(f"Audio volume measurement missing {name} for {path}")
            # Silence (-inf) is a string so JSON stays standards-compliant.
            value = match.group(1)
            audio[f"{name}_db"] = value if "inf" in value else float(value)
        audio["measurement"] = "ffmpeg volumedetect; unweighted sample level, not listening review"
    return {"ok": True, "path": str(path), "probe": info, "checks": checks,
            "decode": {"command": args, "returncode": result.returncode, "frames": frames,
                       "decoded_duration": decoded_duration, "stderr": result.stderr,
                       "progress": result.stdout},
            "audio": audio, "visual_review": "not_performed",
            "audio_listening_review": "not_performed",
            "limitations": ["Full decode and volume statistics are technical checks only.",
                            "No perceptual audio, visual, caption, or editorial review performed.",
                            "Only the first non-attached-picture video and first audio streams are checked."]}
