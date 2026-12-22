# Condend Worker

Service worker Python untuk pipeline RSS-to-Video Automation (Northflank Sandbox). Fase 1 memberi fondasi (loop klaim job dari antrean Postgres cloud dengan lease, heartbeat, health endpoint, logging JSON, CLI). Fase 2 menambahkan pengambilan RSS: fetch aman terhadap SSRF, parsing feed dan sitemap, batas 5 artikel per hari WIB, dedupe + flag near-duplicate, ekstraksi trafilatura dengan adapter fallback, impor historis, serta pemrosesan permintaan manual dari dashboard lewat antrean `ingestion_runs`. Fase 3 menambahkan mesin konten AI: analisis artikel dan eligibility, script berversi, storyboard tervalidasi, prompt berversi untuk Gemini, serta gerbang review admin. Fase 4 menambahkan pipeline media penuh: gambar AI + motion graphics, Edge TTS + subtitle, musik latar, komposisi ffmpeg, QC ffprobe, unggah ke R2, dan pembersihan retensi. Fase 5 menambahkan mode semi auto: prompt pack per scene, unggah klip manual lewat presigned URL, validasi ffprobe, perakitan timeline dengan TTS/subtitle/musik, dan render klip manual. Fase 6 menambahkan keandalan operasional: retry dengan exponential backoff dan resume dari tahap tersimpan, klasifikasi gagal permanen vs sementara, pemakaian provider dan batas kuota, kill switch, serta sweep retensi dan pembersihan file manual.

Semua layanan berjalan di cloud. Tidak ada Supabase lokal atau server lokal yang dibutuhkan; Docker hanya dipakai untuk membangun image worker saat deploy.

## Struktur

```
worker/
├─ src/condend_worker/
│  ├─ cli.py            # condend-worker serve | rss-poll | render | retention-cleanup | healthcheck | r2-setup
│  ├─ config.py         # Settings (pydantic-settings, env/.env)
│  ├─ store.py          # PostgresJobStore + connection pool
│  ├─ storage.py        # ObjectStorage: LocalStorage / R2Storage (boto3)
│  ├─ runner.py         # JobRunner + LeaseKeeper
│  ├─ service.py        # WorkerService loop (serve / --once) + retensi berkala
│  ├─ health.py         # GET /healthz, GET /readyz di $PORT
│  ├─ ai/               # Fase 3: skema, prompt berversi, klien Gemini
│  ├─ ingest/           # Fase 2: fetch SSRF-safe, feed, sitemap, dedupe, ekstraksi, runner, store
│  ├─ media/            # Fase 4-5: gambar, TTS, subtitle, musik, motion graphics, composer, QC, probe, validasi klip manual
│  ├─ ops/              # r2_setup.py, northflank.py (trigger job render)
│  └─ pipeline/         # rss_poll.py, ai_content.py, enqueue.py, media.py, manual_assets.py, render.py, retention.py
├─ tests/               # unit test + integration test (opt-in ke DB cloud)
├─ Dockerfile           # image python:3.12-slim + uv + ffmpeg/ffprobe + font (non-root)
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
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME` | Cloudflare R2 (dipakai `r2-setup`, unggah media Fase 4, dan pembersihan retensi). |
| `R2_ALLOWED_ORIGINS` | JSON array origin dashboard, contoh `["https://condend.vercel.app"]`. Tanpa wildcard. |
| `STORAGE_BACKEND`, `LOCAL_STORAGE_DIR` | `auto` (default; R2 bila semua `R2_*` terisi, selain itu folder lokal), `r2`, atau `local`. `LOCAL_STORAGE_DIR` default `.worker-media`, hanya untuk pengembangan/test. |
| `CF_ACCOUNT_ID`, `CF_API_TOKEN` | Cloudflare Workers AI (FLUX.1 schnell) untuk gambar AI utama. Kosong = langsung fallback. |
| `AI_HORDE_API_KEY`, `AI_HORDE_MODEL`, `AI_HORDE_TIMEOUT_SECONDS` | Cadangan AI Horde. Kunci anonim adalah `0000000000`; timeout default 300 detik. |
| `PIPER_EXECUTABLE`, `PIPER_MODEL_PATH` | Fallback TTS Piper opsional bila Edge TTS gagal atau kuota habis. |
| `MUSIC_TRACK_URLS` | JSON array URL/path trek musik bebas royalti. Kosong atau gagal = bed ambient yang dibuat ffmpeg. `app_settings.music.tracks` juga dibaca. |
| `RENDER_FONTS_DIR`, `RENDER_FONT_PATH`, `RENDER_TIMEOUT_SECONDS`, `RENDER_LEASE_SECONDS` | Font libass, timeout ffmpeg (default 1200 detik), dan lease job render (default 900 detik). |
| `NORTHFLANK_API_BASE_URL`, `NORTHFLANK_API_TOKEN`, `NORTHFLANK_PROJECT_ID`, `NORTHFLANK_RENDER_JOB_ID` | Pemicu best-effort job render one-off di Northflank setelah media prep selesai. Kosong = tidak memicu (job tetap `rendering` menunggu `render` dijalankan). |
| `RETENTION_CHECK_INTERVAL_SECONDS` | Interval sweep retensi pada worker always-on (default 3600 detik, `0` mematikan). |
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
uv run condend-worker render                   # proses job render/media yang menunggu (drain)
uv run condend-worker render --once            # klaim & render maksimal 1 job lalu keluar
uv run condend-worker retention-cleanup        # hapus video R2 yang melewati retention_days
uv run condend-worker retention-cleanup --days 1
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
   - `render`: command `condend-worker render`, one-off (dipicu worker pada Fase 4), 1 vCPU / 2 GB. Image worker Fase 4 sudah menyertakan `ffmpeg`, `ffprobe`, `libx264`, `libass`, dan font Liberation/DejaVu.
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
- Script disimpan di `video_scripts` dengan versi baru setiap regenerasi (versi lama tidak dihapus). Storyboard disimpan di `video_scenes` dan divalidasi: 3-6 scene untuk v1 atau 3-12 scene otomatis untuk v2, total 45-90 detik, narasi/subtitle/prompt wajib ada, tipe visual sesuai mode produksi.
- Mode `manual_clips` juga mengisi `prompt_pack` per scene untuk Fase 5.
- Review admin di `/antrean/<job-id>`: setujui (job menjadi `approved`), buat ulang script (script ditolak, job kembali `queued`), atau buat ulang storyboard (scene dihapus, job kembali `queued`).
- Prompt aktif ada di `src/condend_worker/ai/prompts/<versi>/`; lihat `prompts/README.md` di akar repo.

## Pipeline media (Fase 4)

Setelah script disetujui (atau auto-approve), worker always-on melanjutkan ke tahap media dalam run yang sama, lalu menyerahkan tahap render berat ke job one-off `render`:

- `asset_generating` (progress 52): Pada v2 setiap kalimat memakai gambar sendiri. Pada v1 prompt serupa dapat memakai ulang aset, maksimal `min(6, scenes_max)` aset unik. Durasi scene diukur dari audio TTS ditambah jeda singkat. Provider gambar: Cloudflare Workers AI FLUX schnell, fallback AI Horde. Setiap aset dan pemakaian kuota dicatat di `media_assets` dan `provider_usage`; kegagalan dicoba ulang lalu diganti provider. Scene `motion_graphic` dibuat lokal (template stat card, lower third, judul scene, kutipan) tanpa memanggil provider. Scene `manual_clip` ditolak dengan pesan jelas (milik Fase 5).
- `audio_generating` (progress 72): Edge TTS per scene (fallback Piper bila dikonfigurasi/kuota habis), lalu timeline dihitung (jarak antar scene 0.45 detik, minimum 0.12 detik, padding ke durasi minimum, gagal bila melebihi batas 45-90 detik). SRT, ASS burn-in, voice-over gabungan, dan musik latar (dengan ducking) ditulis ke storage dengan kunci bersufiks uuid agar regenerasi tidak menimpa aset lama.
- `rendering` (progress 88): lease dilepas dan job `render` dipicu (bila `NORTHFLANK_*` diisi). `condend-worker render` mengklaim job lewat `claim_render_job` (menghormati `app_settings.concurrency.render`, default 1, clamp 1-10), menyusun MP4 dengan ffmpeg (xfade antar scene, motion preset `zoom_in`/`zoom_out`/`pan_left`/`pan_right`/`ken_burns`/`parallax`, subtitle ASS, musik ducked), lalu `quality_check`.
- QC (`media/qc.py`) memeriksa integritas file, resolusi/rasio 9:16, fps, codec/container/faststart/audio, durasi, ukuran, bitrate, audio bersuara, subtitle tersinkron, kelengkapan scene, sinkronisasi narasi, frame hitam/korup, dan spot check fakta script vs artikel. Rincian disimpan di `generated_videos.qc_details`; kegagalan menandai job gagal dengan pesan yang bisa ditindaklanjuti.
- Bila lulus, video final, thumbnail, dan SRT diunggah ke R2 (`videos/{article_id}/{job_id}.mp4/.jpg/.srt`), baris `generated_videos` di-upsert, dan job selesai. Thumbnail tetap disimpan sebagai `media_assets`.
- Retensi: worker always-on menjalankan sweep tiap `RETENTION_CHECK_INTERVAL_SECONDS`, dan `condend-worker retention-cleanup` bisa dijalankan manual. File video + SRT dihapus setelah `app_settings.retention_days` (default 3 hari) atau setelah publish; `deleted_at` diisi, thumbnail/metadata/script/storyboard/log tetap tersimpan.
- Regenerasi dari dashboard (`Produksi ulang video`) menghapus `media_assets` job, mereset scene, dan mengembalikan job ke `approved` supaya pipeline media berjalan ulang.

Konfigurasi media (gaya gambar, batas kuota, template branding, motion, musik, subtitle) dibaca dari `app_settings` (`ai`, `image_style`, `branding`, `motion`, `music`, `subtitle`, `video`, `quota_limits`) dan dapat ditimpa environment.

## Mode semi auto (Fase 5)

Job dengan `production_mode = manual_clips` berhenti di `awaiting_manual_assets` setelah script/storyboard disetujui. Dashboard menampilkan prompt pack per scene (copy per scene dan export JSON), lalu menerima unggahan klip per scene:

- Upload dari browser langsung ke R2 memakai presigned PUT (route `POST /api/jobs/[id]/scenes/[sceneId]/clip`); tanpa kredensial R2, pengembangan lokal memakai `LOCAL_MEDIA_DIR` lewat route yang sama (`PUT`). Kredensial tidak pernah dikirim ke browser.
- Setelah unggahan tercatat, job otomatis menjadi `manual_assets_ready` bila semua scene sudah punya klip, atau lewat tombol "Selesaikan upload" (`finalize_manual_assets`).
- Worker mengklaim job `manual_assets_ready`/`assembling`, memvalidasi tiap klip dengan ffprobe (`media/manual_clip.py`): kontainer MP4/MOV/WebM, codec H.264/H.265/VP9/AV1, minimal 1080x1920, rasio 9:16, dan durasi minimal 85% durasi scene. Klip invalid ditandai `rejected` dengan pesan yang bisa ditindaklanjuti dan job kembali ke `awaiting_manual_assets`.
- Bila semua valid, `pipeline/manual_assets.py` menjalankan tahap audio yang sama dengan full auto (TTS, subtitle, musik), memeriksa durasi klip terhadap timeline final, lalu menyerahkan job ke render job.
- Render menormalkan klip saat komposisi: scale/crop 1080x1920, fps 30, potong bila lebih panjang, slow-motion maksimal 15% lalu freeze frame bila lebih pendek; di luar toleransi job gagal dengan pesan jelas. Audio klip dibuang (hanya stream video yang dipakai).
- Pengaturan unggahan ada di `app_settings.manual_clips` (`max_size_mb`, `allowed_extensions`, `min_width`, `min_height`, `aspect_tolerance`, `duration_tolerance`, `deadline_days`).

## Render melalui GitHub Actions

Workflow `.github/workflows/render.yml` merender satu job dan mengunggah hasil ke R2.
Worker utama tetap berjalan di Northflank. GitHub Actions memakai kuota akun untuk
repository privat; runner standar repository publik gratis. Periksa budget dan
kuota sebelum menjalankan. Lihat [penagihan GitHub Actions](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

1. Gabungkan perubahan ini ke branch `main` agar workflow tersedia di GitHub.
2. Di repository GitHub → Settings → Secrets and variables → Actions, buat
   secrets `SUPABASE_DB_URL`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`,
   `R2_SECRET_ACCESS_KEY`, dan `R2_BUCKET_NAME`. Gunakan koneksi database TLS.
3. Buat fine-grained token untuk repository ini dengan izin Actions: Read and write.
   Pada environment service utama isi `GITHUB_RENDER_REPOSITORY=owner/repo`,
   `GITHUB_RENDER_TOKEN` dengan token tersebut, dan `GITHUB_RENDER_REF=main`.
4. Deploy versi worker terbaru. Setelah media siap, worker memicu workflow untuk
   UUID job terkait. Periksa tab Actions dan library video setelah pengujian.
5. Nonaktifkan job render Northflank setelah berhasil. Biarkan service utama dan
   polling RSS berjalan. Kosongkan variabel pemicu render Northflank bila tidak dipakai.

Jika dispatch gagal, jalankan workflow **Render video** secara manual dari tab
Actions dengan UUID job yang masih menunggu render. Jika kuota habis, periksa
billing dan antrean sebelum mencoba lagi. Saat variabel GitHub tidak diisi,
pemicu Northflank yang lama tetap tersedia.

## Keandalan, kuota, dan kill switch (Fase 6)

- **Retry dengan backoff.** Job yang gagal sementara dijadwalkan ulang (`retry_scheduled`) dengan jeda eksponensial dari `app_settings.retry_policy` (`max_retries`, `base_delay_seconds`, `max_delay_seconds`). `video_jobs.next_attempt_at` mencegah klaim sebelum waktunya. Job yang gagal permanen atau kehabisan percobaan menjadi `failed`.
- **Resume dari tahap tersimpan.** Runner memilih jalur berdasarkan `current_stage`, jadi retur melanjutkan dari tahap terakhir (konten, media, assembly, atau render) tanpa mengulang analisis/script.
- **Klasifikasi gagal.** Galat konfigurasi permanen (misalnya API key belum diisi) langsung gagal; galat provider/jaringan diulang. Kill switch bukan kegagalan: job dikembalikan dengan jeda panjang tanpa menghabiskan jatah retry.
- **Kuota.** Worker berhenti mengklaim job saat kill switch aktif, batas video harian tercapai, atau kuota harian Gemini/gambar/TTS tercapai (`production_pause_reason`). Pemakaian dicatat ke `provider_usage` (Gemini request, gambar, karakter TTS, trek musik, detik render).
- **Kill switch.** Saklar di `app_settings.kill_switch`, dapat diubah dari halaman Biaya dan kuota di dashboard. Worker dan render job memeriksanya sebelum mulai.
- **Retensi.** Sweep berkala menghapus file video/SRT kedaluwarsa dari storage dan mempertahankan metadata; file juga bisa dihapus manual dari detail video di dashboard.
# WhatsApp dan retensi R2

Terapkan migrasi `20261222090008_whatsapp_r2_automation.sql` sebelum menjalankan versi worker ini. Di Pengaturan, daftar nomor WhatsApp menggunakan format internasional seperti `628123456789`. Nomor dalam daftar menerima notifikasi dan dapat menyetujui script.

## OpenWA

Atur `OPENWA_BASE_URL`, `OPENWA_API_KEY`, dan `OPENWA_WEBHOOK_SECRET` pada worker yang berjalan terus. Gunakan alamat HTTPS untuk gateway remote dan secret acak minimal 32 karakter. Hubungkan sesi WhatsApp di OpenWA terlebih dahulu.

Worker mencari ID sesi melalui API key dan menyimpan hasilnya selama 60 detik. Jika hanya ada satu
sesi berstatus `ready`, nama sesi tidak perlu diisi. Jika ada beberapa sesi, set
`OPENWA_SESSION_NAME` ke nama unik yang tetap saat sesi dibuat ulang. `OPENWA_SESSION_ID` lama
masih dapat digunakan untuk memilih di antara beberapa sesi tanpa nama, tetapi tidak wajib.

Daftarkan webhook OpenWA untuk event `message.received` ke `https://HOST-WORKER/webhooks/openwa` dengan secret yang sama. Endpoint ini disediakan oleh server health worker, sehingga host worker harus dapat diakses OpenWA melalui HTTPS. Webhook perlu didaftarkan kembali jika sesi lama dihapus dan dibuat ulang. Aktifkan WhatsApp di dashboard setelah konfigurasi siap.

Notifikasi dikirim saat script menunggu review, video selesai, atau job gagal. Untuk menyetujui, balas `APPROVE <kode>` sesuai pesan. Kode berlaku 24 jam dan terikat pada nomor serta versi script. Perubahan script membuat kode lama tidak berlaku. Pengiriman yang gagal dicoba ulang hingga delapan kali.

## Auto approve dan R2

Opsi auto approve menyetujui semua script baru tanpa review ketika aktif. Saat nonaktif, admin dapat menyetujui lewat dashboard atau nomor WhatsApp yang diizinkan.

Opsi auto delete R2 nonaktif secara default. Saat aktif, worker menghapus semua objek di bucket yang berumur minimal 24 jam sejak terakhir diubah, termasuk aset aktif. Bucket tetap ada. Pemeriksaan berjalan berkala sesuai `RETENTION_CHECK_INTERVAL_SECONDS` (default 3600 detik). Kebijakan retensi video lama ditangguhkan selama opsi ini aktif.

Untuk melihat jumlah objek yang memenuhi batas umur tanpa menghapusnya, jalankan `uv run condend-worker r2-expiry-preview` dari folder worker. Pastikan bucket khusus Condend sebelum mengaktifkan opsi. Penghapusan permanen dapat membuat tautan video berhenti berfungsi.
