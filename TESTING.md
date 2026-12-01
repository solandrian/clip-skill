# Verified testing results — v0.1.0

## Pre-publication regression check — December 01, 2026 (UTC)

The current source checkout passed **49 tests, with no skips**, using the isolated Python 3.14.9 helper and local FFmpeg/ffprobe 9.0.1. The checkout import path was asserted before running `python -m unittest discover -s tests -v`; this was not a test of a previously installed wheel.

- Corrected video selection so original rendering, portrait filtering and full-decode verification use the non-attached-picture stream chosen by the probe. Coverage uses generated multistream media with a controlled ffprobe attachment flag; the FFmpeg mapping, rendering and decoding are real. This does not claim every container's cover-art ordering was exercised.
- Corrected null/non-string/NUL-containing URL title/uploader metadata before persistence, preserving valid explicit overrides. These are downloader-fixture tests, not live website downloads.
- Added SRT/VTT coverage for dialogue containing `-->` across auto/manual/rolling modes and malformed-timing rejection. The reported caption issue was not reproducible; no parser change was needed.
- `git diff --check` passed. The two reproduced bugs had failing regression cases before their fixes, followed by passing targeted and full-suite runs.

These are local results; remote CI and publication are checked separately. The initial verification record below is historical and retains its original 44-test count and scope.

## Initial verification record

Checked: **November 29, 2026 (UTC)**. These are local execution results, not remote CI or all-agent certification.

## Environment actually exercised

- Linux, Python **3.14.9**.
- FFmpeg / ffprobe **9.0.1** build with libx264 and drawtext.
- Pillow **13.0.0**; locally discovered DejaVu Sans Bold.
- Tests and media tooling used an isolated helper interpreter. No production-agent install or remote publishing is required by the package.

## Test suite

```bash
python -m unittest discover -s tests -v
```

**44 tests passed.** The full suite was rerun after the final production-code fixes. It covers:

- SRT, VTT and JSON parsing, rolling overlap, manual multiline preservation, invalid timestamps and relative sidecars.
- Complete context pagination without dropped text.
- Validation of IDs, ranks, times, project state and generation options.
- No rendering during survey; generation refused before explicit selection.
- Invalid/empty/duplicate selection rejection; survey digest and source fingerprint checks.
- Re-survey invalidation, multiple chosen moments, repeated generation without overwriting prior outputs, and explicit partial failures.
- Structured CLI output/errors and script execution from an unrelated working directory.
- Real FFmpeg probing/rendering, audio/no-audio handling, original and portrait presets, text fitting and literal special characters.
- Font discovery/override, safe asset filenames, input rotations at right angles, and explicit rejection of unsupported arbitrary portrait rotation.
- Corrupt/truncated output rejection, complete decoding, volume measurement and honest non-perceptual review labels.

TDD evidence during implementation included missing-feature failures, stale-input failures and invalid-generation-option failures before fixes, followed by successful targeted and regression runs. Tests use synthetic media and explicit fixture-only selection text, not manufactured approval for a user's real source.

## Full-resolution CLI acceptance smoke test

A separate temporary **synthetic testsrc2 + sine** source exercised the commands end to end:

1. `init` with a local source and example captions.
2. `context` continued through **4 chunks**.
3. `survey` persisted two illustrative candidates without rendering.
4. `preview` extracted **3 source images** without generating an MP4.
5. `generate` before selection was rejected and created no render directory.
6. An explicitly labeled automated fixture selection chose candidate 1 only.
7. Default portrait generation produced **one 3.0-second, 1080×1920, 30 fps** H.264/AAC clip with **1:1 SAR**.
8. Full decode passed; audio volume was measured; relative SRT, manifest, logs and verification data existed.
9. Independent CLI `verify` and `status` calls succeeded.

The test did not use or bundle private user video. Test source, preview images, output MP4 and path-bearing logs are excluded from the release archive.

## Static checks

- All **13 Python source/test files** parsed with Python 3.10 grammar rules. This is syntax compatibility evidence, **not** a Python 3.10 runtime test.
- Python compilation succeeded.
- Candidate schema checked as JSON Schema Draft 2020-12; illustrative example validated.
- Skill name/directory agreement, frontmatter length constraints and local skill/reference links checked.
- Code/docs scanned for the local user's personal paths and prior video identifiers before packaging.

## Packaging and installed-command checks

- Wheel and source distribution built successfully with `python -m build --no-isolation --wheel --sdist`.
- The wheel was installed into a helper virtual environment. From an unrelated directory, `python -I` imported the installed `site-packages` copy, not the checkout.
- The installed module's `doctor` returned exit code **0** and `ok: true`; the installed `clip-skill --help` entry point also ran.
- Isolation testing caught inherited host `PYTHONPATH` making pip see host-installed Pillow. The installation guide now uses `python -I -m pip` to avoid this false dependency-satisfaction case.
- This does not establish a live downloader test, a remote CI result, or cross-OS runtime compatibility.

## Scope not exercised

- Windows/macOS runtime; their CI jobs are supplied but have not run remotely.
- Live yt-dlp download or any particular website. Downloader construction/error handling was unit tested with fixtures; availability and current extractor/site requirements can change.
- Every AI host's skill discovery or tool permissions. The package is provider-neutral, not a claim of universal integration testing.
- Perceptual visual review or listening approval. Decode, measurements, source images and pixel/layout assertions are automated evidence only.
- Social uploads, GitHub publishing, remote CI or PyPI publishing. None was performed.

## Known design limits

- The agent makes semantic editorial selections; the CLI does not contain a hidden LLM or automatic virality model.
- A selection file is a workflow guard, not human authentication. The agent must still wait for the user's actual reply.
- Project mutation is intended for one local operator at a time, not a public concurrent multi-user rendering service.
- Stale-source checking uses size and mtime, not a cryptographic proof of source identity.
- Portrait arbitrary-angle rotation is rejected; original H.264/yuv420p requires even source dimensions.
- Glyph coverage depends on the supplied/local font. Fonts are not bundled.
- No-caption sources need manual source review or an externally supplied transcript; absence of captions is never called silence.

See README.md for installation and references/security.md for trust boundaries.
