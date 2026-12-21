# Condend

Otomasi RSS ke video vertikal 9:16 yang berjalan sepenuhnya di cloud dengan layanan free tier. Artikel dari feed RSS diolah menjadi analisis, script, storyboard, gambar AI, suara, subtitle, lalu dirender menjadi MP4 1080x1920 di worker Python.

Status saat ini: **Fase 1 (Foundation) selesai di tingkat kode**. Verifikasi lokal sudah dilakukan (migrasi, antrean lease, test worker, dashboard dengan data uji). Provisioning cloud belum dijalankan karena menunggu kredensial milik Anda; ikuti urutan di bawah.

- `PRD.md`: sumber kebenaran produk (v2.0)
- `DESIGN.md`: arah visual dashboard "Meja redaksi terang"
- `worker/README.md`: detail worker, perintah, dan deploy Northflank
- `prompts/README.md`: aturan versioning prompt AI

## Arsitektur singkat

| Bagian | Layanan | Peran |
|---|---|---|
| Database, Auth, antrean | Supabase Cloud (Postgres + RLS + RPC) | 11 tabel, lease antrean lewat `claim_video_job` dan `renew_video_job_lease`, login admin |
| Worker | Northflank Sandbox (Python 3.12) | Service `condend-worker serve` (always-on), job `rss-poll` (cron), job `render` (one-off) |
| Media | Cloudflare R2 | Video, gambar, audio, subtitle, thumbnail |
| Dashboard | Vercel Hobby (Next.js 16) | Halaman Ringkasan, Antrean, Aktivitas |
| AI teks | Google Gemini (Fase 3) | Analisis artikel, script, storyboard |
| Gambar AI | Cloudflare Workers AI FLUX schnell, fallback Pollinations (Fase 4) | Visual scene |
| Suara | Edge TTS, fallback Piper/Kokoro (Fase 4) | Narasi |
| Render | ffmpeg + libass di job `render` (Fase 4) | MP4 9:16 |
| CI/CD | GitHub Actions + integrasi Git Vercel | Lint, typecheck, build, test, lalu trigger build Northflank |

Tidak memakai n8n, stock footage, gambar editorial, maupun AI video generation. Dashboard memakai anon/publishable key + RLS; service role key hanya ada di worker.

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
   - SQL Editor: jalankan `supabase/migrations/20261221090001_init_schema.sql` sampai `...0004_seed_app_settings.sql` berurutan.
   Migrasi idempoten dan aman diulang. Seed `0004` memakai `on conflict do nothing`, jadi daftar admin tidak tertimpa saat push ulang.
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
   Jangan pernah mengisi service role key di Vercel.
3. Deploy. Setiap push ke `main` otomatis dideploy ulang oleh integrasi Git Vercel setelah CI lulus.
4. Buka domain Vercel, login dengan akun admin, pastikan halaman Ringkasan, Antrean, dan Aktivitas terbaca.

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
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME` | kredensial R2 |
| `R2_ALLOWED_ORIGINS` | `["https://<domain-vercel>"]` |

   Biarkan `WORKER_ID` kosong agar tiap replika memakai id unik. `PORT` default 8000.
3. Buat service `condend-worker` dari repositori GitHub (combined service, branch `main`):
   - Dockerfile path: `/worker/Dockerfile` (relatif terhadap root repo), build context: `/worker`
   - Port 8000 HTTP, health check `GET /healthz` (liveness), kesiapan database di `GET /readyz`
   - Plan 0.5 vCPU / 1 GB, 1 replika, pasang secret group di atas
4. Tambahkan job di project yang sama dengan secret group yang sama:
   - `rss-poll`: command `condend-worker rss-poll`, jadwal cron sesuai interval polling (default tiap 15 menit), 0.25 vCPU / 0.5 GB. Masih skeleton sampai Fase 2.
   - `render`: command `condend-worker render`, one-off (dipicu worker pada Fase 4), 1 vCPU / 2 GB. Masih skeleton sampai Fase 4.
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

## Keamanan

- `SUPABASE_SERVICE_ROLE_KEY` dan kredensial R2 hanya di secret worker/Northflank. Jangan pernah menaruhnya di `NEXT_PUBLIC_*`, repo, atau pesan.
- Akses dashboard ditentukan oleh `public.is_admin()` (email di `app_settings.admin_emails`) dan RLS di semua tabel.
- `R2_ALLOWED_ORIGINS` harus origin eksplisit; wildcard ditolak oleh konfigurasi worker.
- `.env`, `.env.local`, `.venv`, `.next`, `supabase/.temp`, dan `supabase/.branches` sudah diabaikan Git.

## Cakupan Fase 1

Sudah ada: monorepo, migrasi schema + RPC antrean dengan lease + RLS, dashboard admin (login, Ringkasan, Antrean dengan filter, Aktivitas, tema terang/gelap), worker (loop klaim job, heartbeat lease, handler smoke `foundation_smoke`, health endpoint, CLI `rss-poll`/`render`/`r2-setup`), CI, dan workflow deploy worker.

Belum dibangun (Fase 2 sampai 6, lihat `PRD.md`): polling RSS dan ekstraksi artikel, mesin AI Gemini, pipeline media Full Auto, unggah klip Semi Auto, render ffmpeg, QC, library video, kuota, dan halaman pengaturan.
