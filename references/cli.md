# CLI reference

Run from any working directory with the prepared interpreter:

```text
python /path/to/clip-skill/scripts/clip.py COMMAND [OPTIONS]
```

Or use `clip-skill COMMAND` after activating the installed environment. Commands emit JSON on stdout. Errors emit structured JSON to stderr and exit nonzero. Do not parse subprocess progress logs as command results.

## doctor

```bash
python scripts/clip.py doctor
```

Checks local FFmpeg/ffprobe, render capabilities, Python/Pillow and font availability. yt-dlp is optional for local sources. This command does not install packages or contact a website.

## init

```bash
python scripts/clip.py init SOURCE --project PROJECT [--captions FILE] [--caption-mode auto|manual|rolling] [--title TEXT] [--credit TEXT] [--language id]
```

A local source is probed and referenced by an absolute runtime path, not copied. A URL is acquired into the project with yt-dlp when available. Existing projects are not silently overwritten. Original-language captions are preferred; an explicit `--captions` path is the most deterministic route.

Caption formats: VTT, SRT, JSON list or `{"segments": [...]}` with numeric start/end/text. `auto` detects rolling formats conservatively; `manual` retains multiline dialogue. A missing transcript is explicit and never treated as proof of silence. Project inputs are runtime/private data and should not be published with this code.

## context

```bash
python scripts/clip.py context --project PROJECT [--start SECONDS] [--end SECONDS] [--max-chars 12000] [--offset 0]
```

Returns bounded transcript context; source metadata is in `project.json`. If `truncated` is true, repeat the same range with `--offset` set to `next_offset` until all relevant source material is surveyed. Do not silently consider only the first chunk. For arbitrary supporting evidence, use the agent's own file/audio/video tools; the CLI does not provide a hidden semantic model.

## survey

```bash
python scripts/clip.py survey --project PROJECT --candidates FILE
```

Imports the agent-authored survey, validates timestamps/IDs/ranks, and writes `candidates.json` plus `candidates.md`. See `examples/candidates.json` and `schemas/candidates.schema.json`. Rank all genuinely strong candidates; no fixed count is required. The example contains illustrative fixture moments and is not a real source survey.

Required candidate fields: id, rank, start, end, title, hook, reason, review. Timestamps are numeric source seconds, not `MM:SS` strings. IDs are path-safe slugs, ranks are contiguous and unique, start/end must be finite and within source duration. Review data describes actual evidence, not a claim of automatic visual/audio review.

**A new survey invalidates selection. No rendering occurs.**

## preview

```bash
python scripts/clip.py preview --project PROJECT --id moment-01
```

Extracts a few explicitly timestamped source images and optional contact sheet. No output clip is generated, and no user selection is required for source inspection. Extracted images are not “reviewed” until an agent or human actually views them.

## select — only after user reply

```bash
python scripts/clip.py select --project PROJECT --ids moment-01 moment-02 --user-choice "Pilih nomor 1 dan 2"
```

Records selected IDs, the user's actual choice text and the current survey digest. Empty/unknown/duplicate selections are errors. This is a state gate, not an identity/authentication mechanism; a coding agent must not fabricate approval.

## generate

```bash
python scripts/clip.py generate --project PROJECT [--preset portrait|original] [--font FILE] [--width 1080] [--height 1920] [--fps 30] [--threads 2] [--timeout 900]
```

Requires a current selection and unchanged source fingerprint. Each selected candidate gets its own new render directory; repeated generation preserves prior outputs. Failures and partial success are reported explicitly. No source is re-downloaded for a new hook.

- `portrait`: default 9:16 canvas, complete source inside a central region, blurred dark background, fitted hook and credit outside the source frame. Square pixels, H.264/yuv420p, AAC when audio exists, faststart.
- `original`: source pixel dimensions without graphic hook/credit overlays. Hook remains an edit asset/metadata. No font is required by this preset. Frame rate is controlled by `--fps`.
- Fonts are discovered locally or supplied explicitly. Unsupported glyphs may require another font. No font is fetched silently.
- Portrait display rotation supports multiples of 90 degrees; other rotation angles are rejected rather than silently distorting the source. Original requires even pixel dimensions for H.264/yuv420p.
- Creator captions remain in the source image; sidecar SRT comes from supplied transcript cues and is offset/clipped to the moment. It is not burned in on top of existing creator captions.
- Audio is preserved without blind gain. No-audio sources are allowed and labeled.

Generation includes technical verification and keeps logs/assets. It does not claim perceptual review or publish outputs.

## verify

```bash
python scripts/clip.py verify VIDEO [--expected-duration SECONDS]
```

Probe the actual output and decode it completely, measuring audio when present. A successful result establishes technical integrity, not intelligibility, lip sync, caption composition or payoff completeness. Inspect/listen with appropriate tools if available and report any limitations.

## status

```bash
python scripts/clip.py status --project PROJECT
```

Inspect project/survey/selection and known renders before resuming. Reuse source media, preserve old renders and avoid choosing a previous scene accidentally. Do not assume an old selection is valid after re-surveying.
