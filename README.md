# Condend

Panduan API tersedia di [API Publik Condend](docs/public-api.md), dengan Swagger di
`/api-docs` dan pengelolaan key di `/developer`.

Otomasi RSS ke video vertikal 9:16 yang berjalan sepenuhnya di cloud dengan layanan free tier. Artikel dari feed RSS diolah menjadi analisis, script, storyboard, gambar AI, suara, subtitle, lalu dirender menjadi MP4 1080x1920 di worker Python.

Status saat ini: **Fase 1 sampai Fase 6 selesai di tingkat kode**. Verifikasi lokal sudah dilakukan (migrasi, antrean lease, polling RSS nyata, impor historis, pipeline AI dengan generator tiruan, pipeline media + render MP4 nyata dengan provider tiruan, mode semi auto dengan klip manual, retry/backoff, kuota, kill switch, dashboard lengkap, library video). Provisioning cloud belum dijalankan penuh karena menunggu kredensial milik Anda; ikuti urutan di bawah.

- `PRD.md`: sumber kebenaran produk (v2.0)
- `DESIGN.md`: arah visual dashboard "Meja redaksi terang"
- `worker/README.md`: detail worker, perintah, dan deploy Northflank
- `prompts/README.md`: lokasi dan aturan versioning prompt AI (berkas aktif ada di paket worker)

## Arsitektur singkat

| Bagian | Layanan | Peran |
|---|---|---|
| Database, Auth, antrean | Supabase Cloud (Postgres + RLS + RPC) | Schema lengkap, lease antrean lewat `claim_video_job`/`claim_render_job`/`renew_video_job_lease`/`claim_ingestion_run`, login admin |
| Worker | Northflank Sandbox (Python 3.12) | Service `condend-worker serve` (always-on: konten AI + media prep + sweep retensi + permintaan manual), job `rss-poll` (cron harian 06:00 WIB), job `render` (one-off, 1 vCPU/2 GB) |
| Media | Cloudflare R2 | Video final, gambar scene, audio, subtitle, thumbnail |
| Dashboard | Vercel Hobby (Next.js 16) | Ringkasan, Sumber, Artikel, Antrean, Gagal, Video (library), Aktivitas, Pengaturan, Biaya dan kuota |
| AI teks | Google Gemini free tier | Analisis artikel, eligibility, script, storyboard (Fase 3) |
| Gambar AI | Cloudflare Workers AI FLUX schnell, fallback AI Horde | Visual scene (Fase 4) |
| Suara | Edge TTS, fallback Piper/Kokoro | Narasi (Fase 4) |
| Render | GitHub Actions + ffmpeg/libass | MP4 9:16 H.264 High + AAC (Fase 4); Northflank tersedia sebagai fallback |
| CI/CD | GitHub Actions + integrasi Git Vercel | Lint, typecheck, build, test, lalu trigger build Northflank |

Tidak memakai n8n, stock footage, gambar editorial, maupun AI video generation. Dashboard memakai anon/publishable key + RLS; service role key hanya ada di worker.

Untuk mengaktifkan render GitHub Actions, ikuti bagian **Render melalui GitHub Actions**
di [worker/README.md](worker/README.md). Runner standar repository privat memakai
kuota GitHub Actions. Periksa budget sebelum menjalankan render.

## Struktur repositori

```
.
├─ apps/web/                # Dashboard Next.js 16 + Tailwind 4
├─ worker/                  # Worker Python (uv) + Dockerfile + test
├─ supabase/migrations/     # Schema, fungsi antrean, RLS, seed app_settings
├─ prompts/                 # Prompt berversi (v1 disiapkan untuk Fase 3)
├─ .github/workflows/       # ci.yml, deploy-worker.yml
├─ PRD.md
└─ DESIGN.md
```

## Prasyarat

- Node.js 24 dan pnpm 9.15 (`corepack enable`)
- Python 3.12 dan [uv](https://docs.astral.sh/uv/) (Docker hanya untuk build image worker)
- Akun Supabase Cloud, Cloudflare (R2), Northflank, Vercel, dan GitHub

## Jalankan lokal

Dashboard (butuh `.env.local` yang menunjuk ke Supabase Cloud):

```powershell
pnpm install
Copy-Item apps/web/.env.example apps/web/.env.local   # isi URL + anon/publishable key
pnpm web:dev                                          # http://localhost:3000
```

Worker (butuh `.env` dengan `SUPABASE_DB_URL` ke Supabase Cloud):

```powershell
cd worker
Copy-Item .env.example .env
uv sync
uv run pytest
uv run ruff check .
uv run condend-worker serve --once
```

Pemeriksaan dari akar repo:

```powershell
pnpm web:lint
pnpm web:typecheck
pnpm web:build
pnpm worker:lint
pnpm worker:test
```

`pnpm exec supabase start` hanya untuk mencoba migrasi di Postgres lokal sementara; hentikan dengan `pnpm exec supabase stop`. Jangan menulis kredensial cloud ke berkas yang di-commit.

## Setup cloud (urut)

### 1. Supabase Cloud

1. Buat project Supabase Cloud (region terdekat, misalnya Singapore).
2. Terapkan migrasi, pilih salah satu:
   - CLI: `pnpm exec supabase login` (atau set `SUPABASE_ACCESS_TOKEN`), lalu `pnpm exec supabase link --project-ref <ref>` dan `pnpm exec supabase db push`.
   - SQL Editor: jalankan `supabase/migrations/20261221090001_init_schema.sql` sampai `20261222090003_phase4_media_pipeline.sql` berurutan.
   Migrasi idempoten dan aman diulang. Seed `0004` memakai `on conflict do nothing`, jadi daftar admin tidak tertimpa saat push ulang. Migrasi Fase 2 menambahkan tabel `ingestion_runs`, kolom ingest pada `rss_sources`/`articles`, fungsi `claim_ingestion_run`, seed sumber CNBC Indonesia, dan setting `daily_article_cap` (5). Migrasi Fase 3 menambahkan status job `approved`, kolom model/prompt pada `video_scripts`, `rejection_reason`, `asset_requirements`, dan setting `eligibility_min_score` (60). Migrasi Fase 4 menambahkan kolom media (`video_scenes.start_seconds`/`generation_error`, `media_assets.metadata`, `generated_videos.subtitle_key`), fungsi `claim_render_job` (menghormati `concurrency.render`), `claim_video_job` yang mencakup tahap media, dan seed setting `tts`/`subtitle`/`branding`/`music`/`motion`/`image_style`. Migrasi Fase 5 menambahkan klaim job `manual_assets_ready`/`assembling`, RPC `finalize_manual_assets`, status scene manual, dan setting `manual_clips`. Migrasi Fase 6 menambahkan `video_jobs.next_attempt_at` untuk backoff, index unik job aktif per artikel+mode, RPC `retry_video_job`/`cancel_video_job`, index pemakaian provider, dan setting `retry_policy`.
3. Catat dari Project Settings → API:
   - Project URL dan anon/publishable key untuk dashboard.
   - Service role key hanya untuk worker.
4. Catat connection string dari Project Settings → Database: pakai session pooler port 5432 atau direct connection, tambahkan `?sslmode=require`. Jangan pakai transaction pooler.
5. Nonaktifkan pendaftaran publik di Authentication → Sign In / Up, lalu buat akun admin lewat Authentication → Users → Add user (auto confirm).
6. Bootstrap admin. `admin_emails` default kosong, jadi belum ada yang lolos `is_admin()` sampai langkah ini dijalankan:

```sql
update public.app_settings
set value = '["email-anda@domain.com"]'::jsonb
where key = 'admin_emails';
```

   Email harus sama dengan email user di Supabase Auth. Untuk beberapa admin: `["a@x.com","b@y.com"]`.
7. Authentication → URL Configuration: Site URL = domain produksi Vercel, Redirect URLs = `https://<domain-vercel>/**` (tambahkan URL preview bila dipakai).

### 2. Dashboard di Vercel

1. Import repositori GitHub di Vercel, Root Directory `apps/web`, Framework Next.js, Node.js 24.
2. Isi Environment Variables untuk Production dan Preview:
   - `NEXT_PUBLIC_SUPABASE_URL`
   - `NEXT_PUBLIC_SUPABASE_ANON_KEY` (atau `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`)
   - `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME` (server-only, untuk presign URL media library)
   Jangan pernah mengisi service role key di Vercel. Kredensial R2 di sini hanya dipakai route handler server untuk membuat presigned URL GET, tidak pernah dikirim ke browser.
3. Deploy. Setiap push ke `main` otomatis dideploy ulang oleh integrasi Git Vercel setelah CI lulus.
4. Buka domain Vercel, login dengan akun admin, pastikan halaman Ringkasan, Sumber, Artikel, Antrean, Video, dan Aktivitas terbaca.

### 3. Cloudflare R2

1. Buat R2 API token (Object Read & Write) dan catat Account ID, Access Key ID, Secret Access Key.
2. Isi `R2_*` dan `R2_ALLOWED_ORIGINS` (JSON array origin dashboard, misalnya `["https://condend.vercel.app"]`, tanpa wildcard) di `worker/.env` atau secret group Northflank.
3. Jalankan:

```powershell
cd worker
uv run condend-worker r2-setup --dry-run   # cetak rencana CORS dan lifecycle
uv run condend-worker r2-setup             # buat bucket, CORS, lifecycle
```

`r2-setup` membuat bucket (default `condend-media`), memasang CORS hanya untuk origin yang dikonfigurasi, serta lifecycle untuk membatalkan multipart upload yang mangkrak (1 hari) dan menghapus objek `tmp/` setelah `R2_TMP_RETENTION_DAYS`. Video final dihapus aplikasi sesuai `retention_days` (default 3 hari), metadata dan thumbnail tetap di Postgres.

### 4. Worker di Northflank

1. Buat project Northflank Sandbox dan hubungkan GitHub.
2. Buat secret group, misalnya `condend-worker-secrets`:

| Variable | Nilai |
|---|---|
| `ENVIRONMENT` | `production` |
| `LOG_LEVEL` | `INFO` |
| `SUPABASE_DB_URL` | connection string session pooler Supabase Cloud, `?sslmode=require` |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | service role key |
| `GEMINI_API_KEY` | kunci Gemini free tier (Fase 3) |
| `GEMINI_MODEL` | opsional, default `gemini-2.5-flash` |
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME` | kredensial R2 |
| `R2_ALLOWED_ORIGINS` | `["https://<domain-vercel>"]` |
| `CF_ACCOUNT_ID`, `CF_API_TOKEN` | Cloudflare Workers AI untuk gambar AI (Fase 4) |
| `NORTHFLANK_API_TOKEN`, `NORTHFLANK_PROJECT_ID`, `NORTHFLANK_RENDER_JOB_ID` | agar worker bisa memicu job render one-off (opsional) |

   Biarkan `WORKER_ID` kosong agar tiap replika memakai id unik. `PORT` default 8000.
3. Buat service `condend-worker` dari repositori GitHub (combined service, branch `main`):
   - Dockerfile path: `/worker/Dockerfile` (relatif terhadap root repo), build context: `/worker`
   - Port 8000 HTTP, health check `GET /healthz` (liveness), kesiapan database di `GET /readyz`
   - Plan 0.5 vCPU / 1 GB, 1 replika, pasang secret group di atas
4. Tambahkan job di project yang sama dengan secret group yang sama:
   - `rss-poll`: command `condend-worker rss-poll`, jadwal cron harian `0 6 * * *` pada zona waktu Asia/Jakarta (06:00 WIB), 0.25 vCPU / 0.5 GB. Job ini membuat satu run `scheduled` dan mengimpor maksimal 5 artikel per hari WIB.
   - `render`: command `condend-worker render`, one-off (dipicu worker pada Fase 4), 1 vCPU / 2 GB. Menyusun MP4, QC, dan unggah ke R2.
5. Verifikasi dari mesin Anda (setelah port HTTP dibuka atau lewat console Northflank): `GET /healthz` mengembalikan `status: ok`, `GET /readyz` mengembalikan `status: ready` bila koneksi Postgres sehat.

Detail perintah worker dan integration test ada di `worker/README.md`.

### 5. CI/CD GitHub

- `.github/workflows/ci.yml` berjalan pada push ke `main` dan pull request: dashboard (lint, typecheck, build) dan worker (ruff, pytest, `docker build`).
- `.github/workflows/deploy-worker.yml` berjalan setelah CI sukses di `main` (atau manual lewat Actions → Deploy Worker → Run workflow). Isi repository secrets:
  - `NORTHFLANK_API_TOKEN`: API token Northflank (perlu izin Project > Services > General > Update)
  - `NORTHFLANK_PROJECT_ID`
  - `NORTHFLANK_SERVICE_ID`
- Workflow memanggil `POST https://api.northflank.com/v1/projects/{projectId}/services/{serviceId}/build` dengan body `{"branch":"main"}`, sehingga Northflank mem-build commit terbaru branch `main` lalu menggulirkan deployment.
- Vercel tidak memakai workflow terpisah; integrasi Git Vercel menangani deploy dashboard.

## Verifikasi kriteria penerimaan Fase 1

| Kriteria PRD | Cara verifikasi | Status |
|---|---|---|
| Worker dapat klaim job dummy dari Postgres | `cd worker; uv run pytest -m integration` dengan `CONDEND_INTEGRATION_DB_URL` ke project cloud (test membuat data lalu rollback/cleanup), atau buat job `queued` lalu `condend-worker serve --once` | Terverifikasi di Postgres lokal sementara; menunggu kredensial untuk cloud |
| Dashboard dapat login dan membaca data | Buka domain Vercel, login admin, cek tiga halaman; uji juga akun non-admin (diarahkan ke `/akses-ditolak`) | Terverifikasi lokal dengan data uji; menunggu env cloud |
| Migrasi dapat dijalankan ulang dengan aman | `pnpm exec supabase db push` dua kali atau jalankan ulang SQL Editor | Terverifikasi lokal (reset dan push ulang) |
| R2 bucket dan lifecycle | `condend-worker r2-setup` lalu cek bucket di dashboard Cloudflare | `--dry-run` terverifikasi lokal; eksekusi nyata menunggu kredensial R2 |

## Verifikasi kriteria penerimaan Fase 2

| Kriteria PRD | Cara verifikasi | Status |
|---|---|---|
| Beberapa sumber RSS dapat dikonfigurasi | Halaman Sumber (tambah, aktif/nonaktif, hapus) atau SQL `rss_sources` | Terverifikasi lokal lewat UI Playwright; cloud menunggu kredensial |
| Impor historis sesuai ketersediaan arsip | `condend-worker rss-poll --historical --from <tanggal> --to <tanggal>` atau formulir Impor historis | Terverifikasi lokal ke CNBC: 71 entri dalam rentang 20 Des dan 38 entri untuk 15-16 Des; maksimal 5 diimpor per run |
| Deteksi otomatis artikel baru | Cron `rss-poll` 06:00 WIB plus tombol Poll sekarang | Terverifikasi lokal (feed CNBC 100 item, 5 diimpor, run berikutnya 0 karena batas harian) |
| Tidak ada entri duplikat | Unique `canonical_url`/`normalized_url` plus cek content hash/guid dan flag near-duplicate | Terverifikasi lokal (run ulang mengimpor 0) |
| Kegagalan ekstraksi tercatat | `articles.extraction_error`, status `extraction_failed`, dan `workflow_logs` | Terverifikasi lewat unit test; cloud menunggu kredensial |

## Verifikasi kriteria penerimaan Fase 3

| Kriteria PRD | Cara verifikasi | Status |
|---|---|---|
| Artikel eligible menghasilkan script individual | Antrekan artikel di halaman Artikel atau `condend-worker enqueue --article-id <uuid>`, lalu jalankan `serve --once` dengan `GEMINI_API_KEY` | Terverifikasi lokal dengan generator tiruan; uji Gemini asli menunggu `GEMINI_API_KEY` |
| Script dan storyboard mengikuti struktur wajib | Validasi worker: hook/konteks/cerita/fakta/penutup, 3-12 scene pada prompt v2, total 45-90 detik | Terverifikasi lewat unit test dan halaman review `/antrean/<id>` |
| Output tidak valid ditolak/diregenerasi | Satu kali regenerasi dengan instruksi perbaikan, lalu job gagal | Terverifikasi lewat unit test |
| Sumber asli tetap terlacak | `article_analysis.article_id`, `video_scripts.article_id`, `video_scenes.job_id`, `model` dan `prompt_version` tercatat | Terverifikasi secara skema dan UI review |

## Verifikasi kriteria penerimaan Fase 4

| Kriteria PRD | Cara verifikasi | Status |
|---|---|---|
| Video MP4 Full Auto terbentuk otomatis tanpa langkah manual | Job `approved` -> media prep -> `render` one-off -> `generated_videos` tanpa intervensi | Terverifikasi lokal end-to-end dengan provider gambar/TTS tiruan + musik ambient: MP4 45.00 detik, 1080x1920, 30 fps, H.264 High/yuv420p, AAC 48 kHz, faststart, 13/13 QC lulus |
| Rasio 9:16, 1080x1920, 45-90 detik | QC `resolution_aspect` dan `duration` di `qc_details` | Terverifikasi (45.00 detik, 1080x1920) |
| Audio dan subtitle tersinkron | QC `narration_sync` dan `subtitles` memakai timestamp TTS; SRT sidecar + ASS burn-in | Terverifikasi (11 cue, narasi berakhir 39.4 detik) |
| Video tampil di library | Halaman `/video` dan `/video/<id>` menampilkan thumbnail, metadata, QC, pemutar, unduhan MP4/SRT | Terverifikasi lokal lewat Playwright (library, filter, detail, API file/thumbnail/subtitle/range 206/download, regenerasi, retensi 410) |
| Retensi menghapus video setelah publish/`retention_days` | `condend-worker retention-cleanup` dan sweep berkala; `deleted_at` diisi, thumbnail/metadata tetap | Terverifikasi lokal (route mengembalikan 410 untuk file/SRT, thumbnail tetap 200) |

QC nyata terhadap provider cloud (Workers AI, Edge TTS jaringan, R2) menunggu kredensial; jalur kode dan komposisi ffmpeg sudah diuji dengan ffmpeg nyata.

## Verifikasi kriteria penerimaan Fase 5

| Kriteria PRD | Cara verifikasi | Status |
|---|---|---|
| User dapat mengunggah klip per scene dan melihat status validasi | Halaman `/antrean/<id>`: prompt pack, upload per scene, status `pending`/`uploaded`/`validated`/`rejected` | Terverifikasi lokal lewat unit test dan build dashboard; klik-through browser belum dilakukan di sesi ini |
| Job berhenti dan melanjutkan tanpa kehilangan state | `awaiting_manual_assets` -> `manual_assets_ready` -> `assembling`; status dan tahap tersimpan di database | Terverifikasi lewat unit test worker |
| Klip invalid ditolak dengan error actionable | Validator ffprobe menandai scene `rejected` dengan pesan spesifik, job kembali menunggu klip | Terverifikasi lewat unit test |
| Video final semi-auto lolos QC | Assembly TTS/subtitle/musik lalu render klip manual | Terverifikasi lokal end-to-end: MP4 nyata dengan QC passed |

## Verifikasi kriteria penerimaan Fase 6

| Kriteria PRD | Cara verifikasi | Status |
|---|---|---|
| Job gagal teridentifikasi dan dapat diretur | Status `retry_scheduled`/`failed`, halaman `/gagal`, RPC `retry_video_job` yang melanjutkan dari tahap tersimpan | Terverifikasi lewat unit test worker dan build dashboard |
| Job selesai tidak terduplikasi | Index unik job aktif per artikel+mode; `generated_videos.job_id` unik | Terverifikasi secara skema |
| Pemakaian kuota tercatat dan kill switch berfungsi | `provider_usage` untuk Gemini/gambar/TTS/musik/render; `production_pause_reason`; toggle kill switch di `/biaya` | Terverifikasi lewat unit test |
| Interupsi worker tidak menghilangkan state | Lease + heartbeat, `next_attempt_at` untuk backoff, resume dari `current_stage` | Terverifikasi lewat unit test |
| Dashboard menampilkan kondisi pipeline sebenarnya | Ringkasan dengan produksi harian dan pemakaian, `/gagal`, `/pengaturan`, `/biaya`, filter `/aktivitas` | Terverifikasi typecheck, lint, dan build Next.js |

## Keamanan

- `SUPABASE_SERVICE_ROLE_KEY`, kredensial R2 (worker), dan `CF_API_TOKEN` hanya di secret worker/Northflank. Jangan pernah menaruhnya di `NEXT_PUBLIC_*`, repo, atau pesan.
- Dashboard memakai anon/publishable key + RLS. Route `/api/videos/[id]/[kind]` memeriksa sesi admin (`requireAdminApi` + `is_admin()`) sebelum menyajikan file; kredensial R2 di Vercel hanya dipakai server-side untuk presigned URL berumur pendek (GET video, PUT/DELETE unggahan klip manual, DELETE pembersihan file), tidak pernah dikirim ke browser.
- Akses dashboard ditentukan oleh `public.is_admin()` (email di `app_settings.admin_emails`) dan RLS di semua tabel.
- `R2_ALLOWED_ORIGINS` harus origin eksplisit; wildcard ditolak oleh konfigurasi worker.
- `.env`, `.env.local`, `.venv`, `.next`, `supabase/.temp`, dan `supabase/.branches` sudah diabaikan Git.

## Cakupan

Sudah ada: monorepo, migrasi schema + RPC antrean video/ingestion/render/retry + RLS, dashboard admin (login, Ringkasan, Sumber, Artikel, Antrean dengan filter, aksi retry/cancel, dan detail review, Gagal, Video library dengan filter dan detail pemutar/QC/unduhan/hapus file, Aktivitas dengan filter, Pengaturan AI dan video, Biaya dan kuota dengan kill switch, tema terang/gelap), worker (loop klaim job, heartbeat lease, retry dengan exponential backoff, health endpoint, CLI `rss-poll`/`enqueue`/`render`/`retention-cleanup`/`r2-setup`), polling RSS dengan batas 5 artikel per hari WIB, impor historis dari sitemap, dedupe + flag near-duplicate, ekstraksi trafilatura dengan adapter fallback, mesin konten AI Gemini (analisis, eligibility, script berversi, storyboard tervalidasi, prompt pack), pipeline media (gambar AI + fallback, motion graphics, Edge TTS + fallback, subtitle SRT/ASS, musik + ducking, render ffmpeg, QC ffprobe, unggah R2, retensi), mode semi auto (prompt pack, unggah klip per scene, validasi ffprobe, assembly, render), kuota dan kill switch, CI, dan workflow deploy worker.

Yang masih menunggu: provisioning cloud penuh (kredensial Gemini, Cloudflare/R2, Northflank, Supabase) dan push migrasi Fase 3 sampai 6 ke Supabase Cloud. Lihat `PRD.md` untuk spesifikasi lengkap.


### Gambar per kalimat

Prompt v2 membuat satu gambar per kalimat untuk mode otomatis. Durasi mengikuti audio TTS tiap kalimat ditambah jeda singkat. Jika total audio terlalu pendek untuk batas video, perpanjang script dan buat ulang storyboard. Jalankan migrasi `20261222090007_horde_sentence_visuals.sql` sebelum membuat konten baru. Cloudflare FLUX menjadi utama dan AI Horde menjadi cadangan.
