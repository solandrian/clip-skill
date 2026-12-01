# Installation and agent integration

## Requirements

- Python 3.10 or newer.
- FFmpeg **and ffprobe executables** on PATH, built with libx264. Portrait mode additionally needs drawtext and a usable font.
- Pillow (installed by this package) for fitting overlay text and preview sheets.
- Optional `yt-dlp[default]` for online sources. The site's current extractor/runtime requirements still apply; local media does not need yt-dlp, an API key, or network access.

Do not install into the agent's own production environment. In the unpacked repository:

### Linux / macOS

```bash
python3 -m venv .venv
.venv/bin/python -I -m pip install ".[youtube]"
.venv/bin/python scripts/clip.py doctor
```

### Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -I -m pip install ".[youtube]"
.\.venv\Scripts\python.exe scripts\clip.py doctor
```

Use that explicit interpreter for the remaining commands. The `-I` installation flag ignores inherited `PYTHONPATH` and user-site injection, preventing an agent host's packages from being incorrectly counted as installed inside the new environment. Drop `[youtube]` for local-only use. System FFmpeg is separate from the Python package; `pip install ffmpeg` is not a substitute for the executables. Use your operating system's normal package manager or the official FFmpeg download guidance. The scripts do not install system packages or use elevated permissions.

If a font is missing, pass `--font` with a local TrueType/OpenType font. Fonts are not bundled. A font may not cover emoji or every script; review output rather than claiming universal text support.

On macOS, Homebrew's minimal `ffmpeg` formula may omit `drawtext`. If `doctor` reports it missing, install the official `ffmpeg-full` formula with `brew install ffmpeg-full`, put `$(brew --prefix ffmpeg-full)/bin` first on PATH, and rerun `doctor`. The full formula is keg-only; installing it alone does not replace another FFmpeg already on PATH. See [Homebrew ffmpeg-full](https://formulae.brew.sh/formula/ffmpeg-full).

## Install as an Agent Skill

Keep the **entire `clip-skill` directory**, including `clip_skill/`, `scripts/`, `references/` and `examples/`. Copying only SKILL.md does not copy the executable implementation.

1. Put/clone this folder into the host's supported skills directory, with the folder named `clip-skill`.
2. Reload/refresh that agent's skills using its own documented mechanism.
3. Prepare the isolated environment as above.
4. Ask the agent to use `clip-skill`, supply a source and say that it must stop after the candidate survey.

The Agent Skills integration guide describes `.agents/skills/` as a cross-client convention, alongside client-specific locations. Discovery varies; do not assume every client automatically scans that path. No vendor-specific path or installer is required by this repo.

## Agents without native skills

Give the agent SKILL.md and tell it where the repo and prepared interpreter are. It must be able to read local files and invoke commands. The same CLI can be called from a custom tool wrapper; all normal outputs are JSON. No MCP server, Hermes installation or provider SDK is required.

## Compatibility status

The implementation targets Python 3.10+ on Linux, macOS and Windows using pathlib and shell-free subprocess arguments. Only environments listed in `TESTING.md` were actually exercised. The presence of a CI workflow is not evidence that remote CI has run.

## Upstream references

- Agent Skills specification: https://agentskills.io/specification
- Agent integration guidance: https://agentskills.io/client-implementation/adding-skills-support
- FFmpeg: https://ffmpeg.org/download.html
- yt-dlp installation and current site/runtime requirements: https://github.com/yt-dlp/yt-dlp
