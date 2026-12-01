# clip-skill

**Satu pipeline clip untuk agen AI. Bukan script baru tiap hook.**

```text
Sumber video
    ↓
Survei seluruh sumber & ranking momen terbaik
    ↓
Tampilkan kandidat + hook + timestamp + alasan
    ↓
USER PILIH MOMEN  ← berhenti di sini dulu
    ↓
Generate hanya pilihan user
    ↓
Verifikasi teknis + MP4 + manifest
```

Paket **Agent Skill + CLI Python** yang tidak bergantung pada Hermes, provider LLM, SDK AI, atau API key tertentu. Agen melakukan penilaian editorial; script menangani media, validasi, status pemilihan, render, dan verifikasi.

> “Plug and play” tetap membutuhkan agen dengan akses filesystem/terminal, Python 3.10+, FFmpeg/ffprobe, dan dependensi render. Agen yang mendukung Agent Skills dapat menemukan `SKILL.md` sesuai mekanisme host-nya. Agen tanpa dukungan skill bisa membaca instruksi dan memanggil CLI yang sama. Ini bukan janji kompatibilitas otomatis dengan semua aplikasi AI.

## Fitur

- Sumber lokal atau URL yang didukung yt-dlp; cache sumber dipakai ulang.
- VTT, SRT, dan JSON transcript; mode manual versus rolling captions.
- Survei semantik oleh agen, ranking kandidat transparan, dan alasan editorial—tanpa skor viral palsu.
- Preview gambar sumber sebelum pemilihan; bukan render clip otomatis.
- Gerbang pilihan user: belum dipilih atau survei berubah → generate ditolak.
- Satu renderer reusable, konfigurasi dan output unik per clip/hook.
- Portrait 9:16 dengan frame sumber utuh, latar blur, hook dan kredit; preset original tanpa overlay.
- Hook di-fit ke font; teks khusus ditangani sebagai teks, bukan ekspresi FFmpeg.
- MP4 H.264/AAC, subtitle sidecar relatif bila tersedia, manifest, log, dan bukti pemeriksaan.
- Decode output penuh dan pengukuran audio; hasil teknis tidak diklaim sebagai review visual/dengar.
- Lokal tidak membutuhkan network atau API AI; URL menggunakan downloader opsional.

## Quick start

Dari folder repo yang sudah diekstrak/di-clone:

```bash
python3 -m venv .venv
.venv/bin/python -I -m pip install ".[youtube]"
.venv/bin/python scripts/clip.py doctor
```

Windows PowerShell: lihat [installation](references/installation.md). Gunakan interpreter `.venv` yang sama untuk semua langkah, bukan Python produksi agen.

Untuk sumber lokal, buat proyek baru dan masukkan subtitle bila ada:

```bash
.venv/bin/python scripts/clip.py init video.mp4 --project projects/demo --captions subtitles.vtt --language id
.venv/bin/python scripts/clip.py context --project projects/demo
```

Baca seluruh transcript dengan continuation yang dikembalikan. Agen meninjau momen dan membuat `candidates.json`, lalu:

```bash
.venv/bin/python scripts/clip.py survey --project projects/demo --candidates candidates.json
.venv/bin/python scripts/clip.py preview --project projects/demo --id moment-01
```

**Tampilkan tabel kandidat dan berhenti.** Jangan memanggil `select` atau `generate` sebelum user benar-benar menjawab.

Setelah user memilih:

```bash
.venv/bin/python scripts/clip.py select --project projects/demo --ids moment-01 --user-choice "Pilih nomor 1"
.venv/bin/python scripts/clip.py generate --project projects/demo
.venv/bin/python scripts/clip.py status --project projects/demo
```

Bisa memilih beberapa ID sekaligus. Untuk sumber online, ganti argumen `video.mp4` pada `init` dengan URL sumber yang sebenarnya. Tidak ada URL atau akun contoh yang diam-diam dipakai.

### Prompt untuk agen

> Gunakan clip-skill untuk sumber ini: [lampirkan video atau URL]. Survei seluruh sumber, tampilkan semua kandidat yang benar-benar kuat lengkap dengan ranking, timestamp, hook, alasan, dan keterbatasan review. Tunggu saya memilih. Setelah saya pilih, generate clip pilihan saya dan verifikasi hasilnya. Jangan upload.

## Yang berubah setiap clip

| Tetap / reusable | Data tiap clip |
|---|---|
| CLI dan renderer | Timestamp mulai/akhir |
| Parser captions dan pemeriksa | Hook, judul, alasan ranking |
| Preset layout | Pilihan preset/font bila diubah |
| Aturan workflow | ID clip, pilihan user, nama output |

Momen sama + hook berbeda berarti varian konfigurasi, bukan copy-paste Python. Jika varian mengubah survei yang sudah dipilih, impor ulang dan minta user mengonfirmasi pilihan terbaru.

## Siapa yang memilih momen terbaik?

Agen AI menilai konteks, premis, payoff, reaksi dan kejelasan dari transcript serta source review yang tersedia. CLI tidak memiliki LLM tersembunyi dan tidak menganggap pendeteksi kata kunci sebagai penilaian kualitas. Tanpa captions, agen perlu review audio/video atau transcript dari alat lain. Keterbatasan harus disebutkan, bukan diisi dialog hasil karangan.

`select --user-choice` hanya mencatat pilihan; ia **tidak mengautentikasi manusia**. Agen yang bisa menulis file masih harus menaati instruksi berhenti dan menunggu user.

## Isi repo

```text
SKILL.md                 # instruksi lintas agen
AGENTS.md                # aturan kontributor/agen coding
clip_skill/              # implementasi reusable
scripts/clip.py          # entry point tanpa ketergantungan cwd
references/              # CLI, instalasi, trust boundaries
examples/                # data ilustratif, bukan survei video nyata
schemas/                 # kontrak kandidat JSON
tests/                   # unit + integration tests, fixture video dibuat saat tes
.github/workflows/       # CI; belum dianggap berjalan sampai ada hasil remote
pyproject.toml           # installable package + command clip-skill
TESTING.md               # hasil pengujian yang benar-benar dilakukan
LICENSE                  # MIT untuk kode repo ini
```

## Tes

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Tes integrasi membuat video sintetis lokal. Tidak perlu mengunduh konten pihak lain atau memakai API key. Lihat [TESTING.md](TESTING.md) untuk hasil aktual dan batas pengujian OS/downloader.

## Pasang ke agen

Salin/clone **seluruh folder repo**, bukan hanya SKILL.md, ke lokasi skill yang didukung host. Untuk agen tanpa skill loader, berikan SKILL.md, lokasi repo, dan interpreter yang sudah disiapkan. [Panduan pemasangan](references/installation.md) menjelaskan prasyarat dan batas portabilitas.

## Upload ke GitHub

Repo ini tidak memerlukan akun GitHub agar bisa dipakai. Untuk mempublikasikan:

1. Buat repo kosong di akun/organisasi pilihanmu.
2. Upload isi folder ini atau tambahkan remote repo tersebut dan push melalui Git.
3. Jangan ikutkan `.venv`, folder proyek, video, transcript pribadi, cookies, atau log sumber. `.gitignore` membantu, tetapi tetap periksa file yang akan diunggah.
4. CI baru bisa diklaim berhasil setelah workflow benar-benar berjalan di GitHub.

Tidak ada push, upload sosial media, tracking, atau pengiriman media ke layanan AI yang dijalankan otomatis oleh paket ini. Lihat [trust boundaries](references/security.md).

## Referensi format dan alat

- [Agent Skills specification](https://agentskills.io/specification)
- [Agent Skills integration](https://agentskills.io/client-implementation/adding-skills-support)
- [FFmpeg](https://ffmpeg.org/)
- [yt-dlp](https://github.com/yt-dlp/yt-dlp)

MIT. Lisensi kode ini tidak menggantikan lisensi dependensi atau hak atas video/font yang kamu gunakan.
