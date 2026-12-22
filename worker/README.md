# Condend Worker

Service worker Python untuk pipeline RSS-to-Video Automation (Northflank Sandbox). Fase 1 memberi fondasi (loop klaim job dari antrean Postgres cloud dengan lease, heartbeat, health endpoint, logging JSON, CLI). Fase 2 menambahkan pengambilan RSS: fetch aman terhadap SSRF, parsing feed dan sitemap, batas 5 artikel per hari WIB, dedupe + flag near-duplicate, ekstraksi trafilatura dengan adapter fallback, impor historis, serta pemrosesan permintaan manual dari dashboard lewat antrean `ingestion_runs`. Fase 3 menambahkan mesin konten AI: analisis artikel dan eligibility, script berversi, storyboard tervalidasi, prompt berversi untuk Gemini, serta gerbang review admin.

Semua layanan berjalan di cloud. Tidak ada Supabase lokal atau server lokal yang dibutuhkan; Docker hanya dipakai untuk membangun image worker saat deploy.

## Struktur

```
worker/
├─ src/condend_worker/
│  ├─ cli.py            # condend-worker serve | rss-poll | render | healthcheck | r2-setup
│  ├─ config.py         # Settings (pydantic-settings, env/.env)
│  ├─ store.py          # PostgresJobStore + connection pool
│  ├─ runner.py         # JobRunner (smoke handler Fase 1) + LeaseKeeper
│  ├─ service.py        # WorkerService loop (serve / --once)
│  ├─ health.py         # GET /healthz, GET /readyz di $PORT
│  ├─ ai/               # Fase 3: skema, prompt berversi, klien Gemini
│  ├─ ingest/           # Fase 2: fetch SSRF-safe, feed, sitemap, dedupe, ekstraksi, runner, store
│  ├─ pipeline/         # rss_poll.py, ai_content.py, enqueue.py, render.py (Fase 4)
│  └─ ops/r2_setup.py   # buat bucket R2 + CORS + lifecycle
├─ tests/               # unit test + integration test (opt-in ke DB cloud)
├─ Dockerfile           # image python:3.12-slim + uv (non-root)
└─ .env.example
```

## Konfigurasi

Salin `worker/.env.example` ke `worker/.env` (hanya untuk lokal) atau isi environment variables di secret group Northflank. Di Fase 1 hanya `SUPABASE_DB_URL` yang wajib untuk `serve`; variabel lain disiapkan untuk `r2-setup` dan fase pipeline berikutnya:

| Variable | Keterangan |
|---|---|
| `SUPABASE_DB_URL` | Connection string Postgres Supabase Cloud dari Project Settings → Database. Pakai **session pooler** (port 5432) atau direct connection, bukan transaction pooler. Tambahkan `?sslmode=require`. |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` (untuk adapter REST/RPC fase berikutnya). |
| `SUPABASE_SERVICE_ROLE_KEY` | Service role key, hanya disimpan di worker. Jangan pernah diekspos ke dashboard atau browser. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Kunci Gemini free tier dan nama model (default `gemini-2.5-flash`). `app_settings.ai.text_model` menimpa nama model saat runtime. |
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME` | Cloudflare R2 (dipakai `r2-setup`, pipeline media mulai Fase 4). |
| `R2_ALLOWED_ORIGINS` | JSON array origin dashboard, contoh `["https://condend.vercel.app"]`. Tanpa wildcard. |
| `RSS_USER_AGENT`, `RSS_REQUEST_TIMEOUT_SECONDS`, `RSS_MAX_FEED_BYTES`, `RSS_MAX_ARTICLE_BYTES`, `RSS_MAX_REDIRECTS` | Batas fetch RSS/artikel: timeout default 20 detik, ukuran feed 5 MB, artikel 8 MB, maksimal 5 redirect. |
| `RSS_NEAR_DUPLICATE_LOOKBACK_DAYS` | Jendela pembanding judul untuk flag near-duplicate (default 7 hari). |
| `INGESTION_LEASE_SECONDS` | Lease run `ingestion_runs` yang diklaim worker (default 900 detik). |

Variabel loop: `WORKER_POLL_INTERVAL_SECONDS` (default 2), `WORKER_LEASE_SECONDS` (default 60), `WORKER_HEARTBEAT_INTERVAL_SECONDS` (default 15, wajib lebih kecil dari lease). Biarkan `WORKER_ID` kosong di Northflank agar tiap replika mendapat id unik `worker-<hostname>-<pid>`.

## Menjalankan

Butuh `uv` (mengelola Python 3.12 otomatis).

```powershell
cd worker
Copy-Item .env.example .env    # lalu isi SUPABASE_DB_URL ke project Supabase Cloud
uv sync
uv run condend-worker serve
```

Perintah lain:

```powershell
uv run pytest                                  # unit test (tanpa database)
uv run ruff check .
uv run pytest -m integration                   # opsional: butuh CONDEND_INTEGRATION_DB_URL
uv run condend-worker serve --once             # klaim & proses maksimal 1 job lalu keluar
uv run condend-worker enqueue --article-id <uuid>  # antrekan job produksi untuk artikel
uv run condend-worker enqueue --article-id <uuid> --mode manual_clips
uv run condend-worker rss-poll                 # polling harian: ambil maks 5 artikel hari ini (WIB)
uv run condend-worker rss-poll --manual        # tandai run sebagai trigger manual
uv run condend-worker rss-poll --historical --from 2026-12-15 --to 2026-12-16
uv run condend-worker rss-poll --source-id <uuid>   # batasi ke satu sumber
uv run condend-worker render                   # skeleton job render (Fase 4)
uv run condend-worker healthcheck              # cek http://127.0.0.1:$PORT/healthz
uv run condend-worker r2-setup --dry-run       # cetak rencana CORS + lifecycle tanpa memanggil R2
```

`serve` menjalankan HTTP server di `$PORT` (default 8000): `/healthz` untuk liveness, `/readyz` untuk kesiapan koneksi database.

Integration test membuat data uji lalu rollback/cleanup; arahkan `CONDEND_INTEGRATION_DB_URL` ke project Supabase (idealnya project dev, jangan produksi saat ada job berjalan, karena test klaim job prioritas tertinggi yang tersedia).

## Deploy ke Northflank Sandbox

1. Buat secret group (mis. `condend-worker-secrets`) berisi variabel di atas. Service role key dan R2 credentials hanya di sini.
2. Buat service `condend-worker` dari repo GitHub (build dengan Dockerfile path `/worker/Dockerfile`, build context `/worker`, keduanya relatif terhadap root repo), port internal `8000`, health check HTTP `GET /healthz` port 8000.
3. Resource: 0.5 vCPU / 1 GB, 1 replika. Build & deploy otomatis dari branch `main`.
4. Tambahkan job:
   - `rss-poll`: command `condend-worker rss-poll`, cron harian `0 6 * * *` zona waktu Asia/Jakarta (06:00 WIB), resource 0.25 vCPU / 0.5 GB, secret group yang sama.
   - `render`: command `condend-worker render`, one-off (dipicu worker pada Fase 4), 1 vCPU / 2 GB. Mulai Fase 4 image worker akan menyertakan `ffmpeg` dan `ffprobe`.
5. Jalankan smoke test sekali: `condend-worker serve --once` dengan job dummy atau gunakan job uji di DB.

`.github/workflows/deploy-worker.yml` memicu build dan deploy Northflank setelah CI lulus (butuh repository secrets `NORTHFLANK_API_TOKEN`, `NORTHFLANK_PROJECT_ID`, dan `NORTHFLANK_SERVICE_ID`). Workflow memanggil endpoint Start service build dengan body `{"branch":"main"}`, sehingga commit terbaru branch `main` langsung dibangun dan digulirkan ke service.

## R2

```powershell
# isi R2_* dan R2_ALLOWED_ORIGINS di .env
uv run condend-worker r2-setup
```

Perintah ini membuat bucket jika belum ada, memasang CORS (hanya origin dashboard yang dikonfigurasi, method `PUT`/`GET`/`HEAD`, header `Content-Type`/`Range`) dan lifecycle: membatalkan multipart upload yang tidak selesai setelah 1 hari serta menghapus objek di prefix `tmp/` setelah `R2_TMP_RETENTION_DAYS`. Video final dan aset tidak memakai aturan lifecycle; penghapusannya diatur aplikasi sesuai `retention_days` (default 3 hari) agar metadata dan thumbnail di Postgres tetap tersimpan.

## Lease dan alur klaim (Fase 1)

- `public.claim_video_job(worker_id, lease_seconds)` mengklaim satu job `queued`/`retry_scheduled` yang lease-nya kosong/kedaluwarsa dengan `FOR UPDATE SKIP LOCKED`, urut `priority DESC, created_at ASC`.
- Worker memperpanjang lease via `public.renew_video_job_lease(job_id, worker_id, lease_seconds)` selama memproses.
- Handler smoke Fase 1: set `current_stage = 'foundation_smoke'`, `progress = 50`, lalu `status = 'completed'`, `progress = 100`, `completed_at = now()`, serta menulis `workflow_logs`. Semua update dikunci `lease_owner = worker_id` agar worker yang kehilangan lease tidak menimpa state.
- Fase 2+ mengganti handler smoke dengan dispatcher pipeline bertahap.

## Ingestion RSS (Fase 2)

- Sumber: tabel `rss_sources`; migrasi Fase 2 men-seed CNBC Indonesia (`https://www.cnbcindonesia.com/rss`).
- Hari WIB: "berita hari ini" adalah tanggal kalender Asia/Jakarta dari `published_at` (fallback waktu sekarang). Nilainya disimpan di `articles.wib_published_date` lewat trigger dan dipakai untuk menghitung batas.
- Batas harian: `app_settings.daily_article_cap` (default 5) untuk seluruh sumber, dihitung per tanggal terbit WIB. `pg_advisory_xact_lock` mencegah dua run bersamaan melampaui batas.
- Urutan pemilihan: judul berawalan `Video:` dilewati, sisanya diurutkan terbaru ke terlama. Polling harian hanya mengambil artikel hari ini; impor historis hanya rentang tanggal yang diminta dan maksimal 5 artikel per run.
- Dedupe: URL dinormalisasi (tanpa fragment dan parameter tracking) dan unik pada `canonical_url`/`normalized_url`; content hash dan `source_guid` ikut dicek; judul yang mirip ditandai `near_duplicate_of` tanpa dibuang.
- Kegagalan ekstraksi tetap memakai slot hari itu: artikel tersimpan dengan status `extraction_failed`, pesan di `articles.extraction_error`, dan log di `workflow_logs`.
- Ekstraksi: `trafilatura` terlebih dahulu, lalu adapter fallback (saat ini `NullFallbackExtractor`, belum memanggil provider eksternal).
- Fetch: hanya http/https, tanpa credential di URL, host harus resolve ke IP publik (loopback/private/link-local/metadata ditolak), redirect divalidasi, dengan timeout dan batas ukuran.
- Impor historis menemukan artikel dari sitemap berita situs (`sitemap_url` atau `<website_url>/sitemap.xml`). Batas arsip yang terdeteksi dicatat di `rss_sources.archive_oldest_at`, dan item di luar ketersediaan arsip tidak diklaim.
- Permintaan manual dan impor historis dari dashboard masuk sebagai baris `ingestion_runs` berstatus `queued`; worker `serve` mengklaimnya lewat `claim_ingestion_run`.

## Mesin konten AI (Fase 3)

- `condend-worker enqueue --article-id <uuid>` (atau tombol "Antrekan produksi" di halaman Artikel) membuat job `video_jobs` bila belum ada job terbuka.
- Worker memproses job bertahap: `analyzing` -> `script_generating` -> `storyboard_generating` -> `awaiting_review` (atau `approved` bila `approval_required` dimatikan).
- Gemini dipanggil dengan structured output (Pydantic schema) dan `prompt_version` dari `app_settings.ai.prompt_version`. Output divalidasi; kegagalan memicu satu kali regenerasi dengan instruksi perbaikan, lalu job ditandai gagal.
- Eligibility menggabungkan jawaban model dan ambang `app_settings.eligibility_min_score` (default 60). Artikel ditolak tidak menghasilkan script.
- Script disimpan di `video_scripts` dengan versi baru setiap regenerasi (versi lama tidak dihapus). Storyboard disimpan di `video_scenes` dan divalidasi: 3-6 scene, total 45-90 detik, narasi/subtitle/prompt wajib ada, tipe visual sesuai mode produksi.
- Mode `manual_clips` juga mengisi `prompt_pack` per scene untuk Fase 5.
- Review admin di `/antrean/<job-id>`: setujui (job menjadi `approved`), buat ulang script (script ditolak, job kembali `queued`), atau buat ulang storyboard (scene dihapus, job kembali `queued`).
- Prompt aktif ada di `src/condend_worker/ai/prompts/<versi>/`; lihat `prompts/README.md` di akar repo.
