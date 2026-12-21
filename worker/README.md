# Condend Worker

Service worker Python untuk pipeline RSS-to-Video Automation (Northflank Sandbox). Fase 1 berisi fondasi: loop klaim job dari antrean Postgres cloud (`claim_video_job` dengan lease), heartbeat lease, health endpoint, logging JSON, entrypoint CLI untuk job `rss-poll` dan `render`, serta utilitas provisioning R2.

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
│  ├─ pipeline/         # placeholder rss_poll.py (Fase 2), render.py (Fase 4)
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
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME` | Cloudflare R2 (dipakai `r2-setup`, pipeline media mulai Fase 4). |
| `R2_ALLOWED_ORIGINS` | JSON array origin dashboard, contoh `["https://condend.vercel.app"]`. Tanpa wildcard. |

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
uv run condend-worker rss-poll                 # skeleton job terjadwal (Fase 2)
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
   - `rss-poll`: command `condend-worker rss-poll`, cron sesuai interval default (mis. tiap 15 menit), resource 0.25 vCPU / 0.5 GB, secret group yang sama.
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
