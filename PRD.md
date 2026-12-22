# PRODUCT REQUIREMENTS DOCUMENT (PRD)
# RSS-to-Video Automation

**Version:** 2.0  
**Status:** Final — MVP Specification  
**Date:** 21 Desember 2026  
**Product Type:** AI-powered Content Automation Platform (cloud-only, free-tier)  
**Primary Language:** Configurable (default: Bahasa Indonesia)  
**Video Format:** Vertical 9:16  
**Primary Output:** Individual short-form videos from RSS articles  
**Production Modes:** Full Auto & Semi Auto (manual clips)

> **Catatan versi 2.0:** n8n dihapus dan diganti worker TypeScript/Python di Northflank; Creatomate/Shotstack diganti ffmpeg; stock footage, editorial image, dan AI video generation dihapus — visual 100% gambar AI + motion graphics; ditambahkan mode semi-otomatis dengan upload klip manual per scene; media storage memakai Cloudflare R2 dengan kebijakan hapus setelah terbit; biaya diganti menjadi pemantauan kuota free tier.

---

## 1. Ringkasan Produk

### 1.1 Deskripsi

RSS-to-Video Automation adalah aplikasi web yang otomatis memantau sumber RSS, mengambil isi lengkap artikel, menganalisisnya dengan AI, lalu mengubah setiap artikel yang layak menjadi satu video pendek vertikal 9:16 yang siap dipublikasikan.

Seluruh proses berjalan di cloud menggunakan layanan free tier: worker di Northflank, database dan antrean di Supabase, media di Cloudflare R2, dashboard di Vercel, serta AI teks dari Google Gemini. Tidak ada n8n, server lokal, Oracle, Creatomate/Shotstack, maupun API berbayar di dalam pipeline.

Visual video dibuat 100% dari **gambar AI yang dianimasikan** (zoom/pan/Ken Burns/parallax) dan **motion graphics** — tanpa stock footage, tanpa editorial image, dan tanpa AI video generation. Voice-over dihasilkan Edge TTS, subtitle dibakar dengan libass, dan komposisi akhir dirender dengan ffmpeg.

Sistem mendukung dua cara produksi:

1. **Full Auto** — seluruh proses dari artikel sampai video selesai tanpa intervensi manusia (kecuali approval yang dapat dimatikan).
2. **Semi Auto (manual clips)** — sistem menyiapkan script, storyboard, dan prompt pack per scene; pengguna membuat klip video secara manual di tool eksternal pilihan sendiri (Flow, Veo, Kling, dan sejenisnya), mengunggah klip per scene, lalu sistem menyusun voice-over, subtitle, musik, motion graphics, dan render final secara otomatis.

### 1.2 Visi

Membangun pipeline produksi konten video yang murah, andal, dan dapat diskalakan — mampu mengubah artikel RSS menjadi video pendek berkualitas secara otomatis, dengan opsi kontrol manual pada bagian visual bila diinginkan.

### 1.3 Prinsip Produk

1. **Cloud-only** — semua komponen berjalan di layanan cloud; tidak ada server lokal.
2. **Free-tier** — seluruh layanan berada dalam kuota gratis; tidak ada API berbayar di pipeline.
3. **Automated** — pekerjaan manual diminimalkan; mode semi-auto tetap terotomatisasi pada tahap assembly.
4. **Reliable** — setiap proses memiliki status, log, lease, dan mekanisme recovery.
5. **Scalable** — tahap pipeline independen, antrean persisten, concurrency configurable.
6. **Content integrity** — script orisinal berbasis fakta dari sumber yang dapat ditelusuri; tidak mengarang fakta.
7. **Traceable** — setiap video dapat dilacak ke artikel asal, script, storyboard, prompt, dan log produksinya.

### 1.4 Alur Inti

```
RSS Sources → Article Collection → Full Article Extraction → Deduplication
→ AI Analysis → Eligibility → Script → Storyboard
→ [Full Auto: AI Images + Motion Graphics]  atau  [Semi Auto: Prompt Pack + Upload Klip]
→ Voice-over → Subtitles → Video Rendering → Quality Control → Video Library → (Publishing)
```

### 1.5 Dua Mode Produksi

| Aspek | Full Auto | Semi Auto (manual clips) |
|---|---|---|
| Visual | Gambar AI (Workers AI FLUX / AI Horde) dianimasikan + motion graphics | Klip video dibuat pengguna di tool eksternal, diunggah per scene |
| Voice-over | Edge TTS otomatis | Edge TTS otomatis (audio klip dibuang secara default) |
| Subtitle, musik, transisi, render, QC | Otomatis | Otomatis |
| Intervensi manusia | Hanya approval (configurable) | Generate & upload klip per scene + approval |
| Biaya pipeline | Rp0 (free tier) | Rp0 (biaya tool video ditanggung pengguna di luar pipeline) |
| Status khusus | `asset_generating` | `awaiting_manual_assets`, `manual_assets_ready`, `assembling` |

---

## 2. Tujuan dan Metrik Keberhasilan

### 2.1 Tujuan Utama

- Mengumpulkan artikel dari banyak RSS feed secara otomatis.
- Mengambil seluruh artikel yang tersedia dan dapat diakses dari sumber.
- Mendeteksi artikel baru dan mencegah duplikasi.
- Mengekstrak konten artikel secara lengkap.
- Menganalisis artikel dan menilai kelayakan produksi dengan AI.
- Menghasilkan script dan storyboard individual per artikel.
- Menyediakan dua mode produksi visual (full auto & semi auto).
- Menghasilkan voice-over, subtitle, dan video final 9:16.
- Menyimpan video serta metadata secara terstruktur dengan kebijakan retensi.
- Menyediakan monitoring seluruh pipeline dan pemakaian kuota free tier.

### 2.2 Metrik Keberhasilan

| Metric | Target Awal |
|---|---|
| Duplicate article processing | 0 duplicate jobs |
| RSS ingestion success | ≥ 95% |
| Article extraction success | ≥ 90% |
| Valid video output | ≥ 95% |
| Failed job recovery | Retry otomatis dengan backoff |
| Video format | 9:16 |
| Video resolution | 1080 × 1920 |
| Video duration | 45–90 detik |
| Processing traceability | 100% job memiliki log |
| Manual clip validation success | ≥ 90% upload lolos validasi pertama |
| Free-tier compliance | 100% pemakaian tercatat dan di bawah kuota |
| Target volume | 5–10 video/hari |

Target merupakan sasaran awal yang divalidasi melalui pengujian, bukan jaminan performa.

---

## 3. Pengguna dan Peran

### Primary User

Administrator/pemilik platform yang mengelola sumber artikel, konfigurasi AI, produksi video, dan kuota layanan.

### Tanggung Jawab

- Menambahkan dan mengelola RSS Sources.
- Mengatur kategori, bahasa, dan mode produksi default.
- Memantau artikel yang dikumpulkan.
- Meninjau eligibility, script, dan storyboard.
- Membuat dan mengunggah klip manual pada mode semi-auto.
- Mengelola production queue dan menangani failed jobs.
- Meninjau video hasil produksi di library.
- Mengelola API configuration, kuota, dan kill switch.
- Memantau pemakaian layanan free tier.

### Akses

- Dashboard dilindungi Supabase Auth.
- Hanya email admin yang diizinkan (allowlist) yang dapat mengakses dashboard.
- Worker menggunakan service role secara terbatas; RLS aktif pada seluruh tabel.

---

## 4. Functional Requirements

### FR-01: RSS Source Management

Sistem menyediakan pengelolaan sumber RSS.

Features:
- Add, edit, delete, dan disable RSS source.
- Validasi URL feed (format, aksesibilitas, tipe konten).
- Fetch metadata feed (judul, deskripsi, jumlah item).
- Konfigurasi polling interval.
- Konfigurasi kategori dan bahasa artikel.
- Enable/disable monitoring.
- Menampilkan last successful synchronization.
- Menampilkan source health (healthy, degraded, failing).

RSS Source Properties:
- Name
- Feed URL
- Website URL
- Category
- Language
- Polling interval
- Enabled status
- Last synchronized
- Last error
- Health status

### FR-02: Historical Article Import

Sistem mendukung pengambilan artikel lama (backfill).

Requirements:
- Mengambil artikel yang tersedia dari RSS archive.
- Mendukung sitemap atau API sumber bila tersedia.
- Pagination untuk sumber yang mendukung.
- Menghindari pengambilan artikel berulang.
- Menampilkan jumlah artikel ditemukan, diimpor, dan dilewati.
- Mendukung pembatasan rentang tanggal.
- Menyimpan batas arsip yang berhasil diakses.

Catatan: RSS standar tidak menjamin seluruh arsip tersedia. Sistem tidak boleh mengklaim berhasil mengambil artikel yang tidak tersedia dari sumber.

### FR-03: Automatic RSS Monitoring

Sistem memeriksa sumber RSS secara berkala melalui cron job `rss-poll` di Northflank (default setiap 15 menit, configurable per source).

Requirements:
- Scheduled polling sesuai interval per source.
- Fetch item baru.
- Normalize metadata artikel.
- Deteksi artikel baru dan duplikat.
- Simpan article records.
- Catat source errors.
- Retry ingestion yang gagal.
- Polling tidak boleh menunggu proses render.

### FR-04: Full Article Extraction

Sistem mengambil isi lengkap artikel dari URL sumber menggunakan `trafilatura` (default) dengan opsi fallback provider eksternal gratis.

Data:
- Title
- Author
- Publication date
- Canonical URL
- Description
- Full article content
- Featured image
- Website name
- Category
- Language

Requirements:
- Support multiple extraction methods melalui adapter.
- Membersihkan elemen HTML yang tidak relevan.
- Mempertahankan struktur konten penting.
- Validasi panjang dan kualitas konten hasil ekstraksi.
- Mencatat extraction method.
- Mencatat extraction failures.
- Menghormati pembatasan akses sumber dan ketentuan yang berlaku.
- Proteksi SSRF: hanya http/https, blokir alamat privat/internal, batas ukuran dan waktu fetch.

### FR-05: Article Deduplication

Sistem mencegah artikel diproses berulang.

Deduplication keys:
- Canonical URL (unique)
- Normalized URL (unique)
- Content hash (indexed)

Artikel dengan URL berbeda tetapi konten sama atau sangat mirip ditandai untuk pemeriksaan tambahan (near-duplicate flag), tidak otomatis diproduksi.

### FR-06: AI Article Analyzer

Google Gemini (free tier) digunakan untuk menganalisis artikel.

AI Tasks:
- Topic classification.
- Content summarization.
- Main fact extraction.
- Entity extraction.
- Date and number extraction.
- Story angle identification.
- Article quality assessment.
- Video eligibility assessment.
- Estimated video duration.

Output harus berupa structured JSON yang tervalidasi terhadap schema. Jika output tidak valid, sistem melakukan satu kali regenerasi dengan instruksi perbaikan; jika tetap gagal, artikel ditandai gagal analisis.

AI tidak boleh mengarang fakta yang tidak terdapat dalam sumber atau menyajikan klaim yang belum diverifikasi sebagai fakta. Setiap fakta utama harus dapat dilacak ke bagian artikel sumber.

### FR-07: Article Eligibility & Filtering

Artikel dinilai sebelum masuk produksi.

Evaluation criteria:
- Content quality.
- Information value.
- Source reliability.
- Storytelling potential.
- Content completeness.
- Duplicate story detection.
- Copyright dan sensitive-content checks.

Status artikel:
- Pending Review
- Eligible
- Rejected
- Duplicate
- Extraction Failed

### FR-08: AI Script Generation

Sistem menghasilkan naskah video individual per artikel.

Requirements:
- Storytelling orisinal, bukan salinan artikel.
- Opening hook yang menarik.
- Konteks yang relevan.
- Fakta utama dan fakta pendukung.
- Closing natural.
- Akurasi faktual terjaga.
- Bahasa dan tone configurable (default Bahasa Indonesia, tone informatif).
- Target 45–90 detik.
- Script dapat diedit dan di-approve oleh admin.
- Script memiliki versi; regenerasi membuat versi baru tanpa menghapus versi lama.

Script structure:
1. Hook.
2. Context.
3. Main Story.
4. Supporting Facts.
5. Closing.

### FR-09: AI Storyboard Generation

Setiap script memiliki storyboard per scene.

Scene properties:
- Scene ID
- Scene order
- Duration
- Narration
- Subtitle text
- Visual type
- Visual prompt
- Negative prompt
- Motion preset (zoom in/out, pan, Ken Burns, parallax)
- Asset requirements
- Transition
- Generation status

Visual type bergantung pada mode:
- **Full Auto:** `ai_image`, `motion_graphic`
- **Semi Auto:** `manual_clip` (dengan prompt pack), `motion_graphic`

Storyboard harus tervalidasi sebelum asset generation/upload dimulai:
- Total durasi scene berada dalam 45–90 detik.
- Setiap scene memiliki narasi dan subtitle text.
- Setiap scene memiliki prompt visual yang lengkap.

### FR-10: Production Modes

Sistem menyediakan dua mode produksi.

Requirements:
- Mode default diatur di Settings (`auto` atau `manual_clips`).
- Mode dapat di-override per artikel/job sebelum produksi dimulai.
- Tahap analysis, eligibility, script, dan storyboard sama untuk kedua mode.
- Mode menentukan tahap produksi visual dan state job.
- Mode tercatat pada job dan ditampilkan di queue, detail job, dan library.
- Mengubah mode hanya diperbolehkan sebelum tahap aset dimulai.

### FR-11: Asset Generation — Full Auto

Sistem menghasilkan aset visual otomatis berdasarkan storyboard.

Requirements:
- Generate gambar AI melalui Cloudflare Workers AI (FLUX schnell), fallback AI Horde.
- Untuk produksi otomatis dengan prompt v2, gunakan satu gambar per kalimat (3–12 scene). Durasi gambar mengikuti audio kalimat dan jeda singkat.
- Prompt gambar mencakup gaya konsisten, komposisi vertikal, tanpa teks/watermark/logo.
- Terapkan motion preset saat render (bukan video generation).
- Motion graphics: kartu statistik, lower third, judul scene, kutipan, transisi.
- Asset metadata dan lisensi/provider tercatat.
- Retry dan replacement asset yang gagal.
- Efisiensi kuota: hindari generate gambar berlebihan.

### FR-12: Prompt Pack & Manual Clip Upload — Semi Auto

Sistem menyiapkan paket instruksi dan menerima klip manual dari pengguna.

Prompt pack per scene:
- Visual prompt dan negative prompt (tanpa teks, watermark, logo, narasi).
- Durasi target scene.
- Spesifikasi: 9:16, minimal 1080 × 1920, 30 fps.
- Arahan kamera (zoom/pan/dolly) dan catatan konsistensi gaya antar scene.
- Opsional: still image referensi (gambar AI) untuk image-to-video.
- Tombol copy per scene dan export seluruh prompt pack (JSON).

Upload klip:
- Upload per scene langsung dari browser ke R2 menggunakan presigned URL.
- Format: MP4, MOV, WebM. Maksimal 200 MB per klip.
- Audio klip dibuang secara default (opsional mempertahankan audio).
- Validasi otomatis dengan ffprobe: integritas file, codec, resolusi, aspect ratio, durasi, fps.
- Normalisasi saat assembly: scale/crop ke 1080 × 1920, fps 30.
- Klip lebih panjang dipotong sesuai durasi scene; klip lebih pendek hingga 15% dapat diperpanjang dengan slow-motion/freeze; di luar toleransi ditolak.
- Status per scene: `pending`, `uploaded`, `validated`, `rejected`.
- Re-upload/replace diperbolehkan hingga job difinalisasi.
- Tombol "Selesaikan Upload" melanjutkan job; job juga dapat auto-resume saat semua scene tervalidasi.
- Deadline upload opsional dengan pengingat in-app.

### FR-13: AI Voice-over

Requirements:
- Generate narasi dari script yang telah di-approve.
- Provider default: Edge TTS; fallback: Piper/Kokoro (open source di worker).
- Dukungan pemilihan voice, bahasa, dan kecepatan bicara.
- Simpan audio di R2.
- Simpan word boundary/timestamp dari TTS untuk sinkronisasi subtitle.
- Validasi output audio (durasi, format, bukan file kosong).
- Dukung regenerasi.

### FR-14: Subtitle Generation

Requirements:
- Generate subtitle dari narasi dan timestamp TTS.
- Timestamp akurat dan tersinkron dengan audio.
- Output SRT (sidecar) dan ASS (burn-in).
- Tipografi dan posisi subtitle configurable.
- Hindari text overflow (line wrapping dan safe area).
- Validasi sinkronisasi subtitle terhadap audio.

### FR-15: Video Composition & Rendering

Komposisi video dilakukan dengan ffmpeg di job `render` Northflank.

Requirements:
- Menggabungkan scene (gambar AI dengan motion, klip manual, motion graphics).
- Menambahkan voice-over.
- Menambahkan background music bebas royalti (Pixabay Music) dengan ducking.
- Menambahkan subtitle (burn-in ASS + sidecar SRT).
- Transisi antar scene (xfade).
- Animated text dan branding configurable.
- Menghasilkan MP4 final.
- Proses asynchronous; status render tercatat.
- Render job berjalan terpisah dari service worker (1 vCPU / 2 GB).
- Satu render pada satu waktu pada free tier (concurrency configurable).

### FR-16: Video Specifications

| Property | Specification |
|---|---|
| Resolution | 1080 × 1920 |
| Aspect ratio | 9:16 |
| Orientation | Portrait |
| Frame rate | 30 FPS |
| Video codec | H.264 (High profile) |
| Audio codec | AAC 128 kbps, 48 kHz |
| Container | MP4 (faststart) |
| Duration | 45–90 detik |
| Target bitrate | 3.5–4.5 Mbps |
| Max file size | ±50 MB (untuk kompatibilitas platform sosial) |

### FR-17: Video Quality Control

Setiap video melewati quality checks sebelum masuk library.

Validation:
- File integrity (ffprobe).
- Resolusi dan aspect ratio benar.
- Durasi valid.
- Audio tersedia.
- Subtitle tersedia dan tersinkron.
- Scene completeness (semua scene terpakai).
- Narration synchronization.
- Visual consistency (tidak ada frame hitam/korup).
- Factual consistency (spot check script vs artikel).
- Untuk semi-auto: semua klip manual lolos validasi sebelum assembly.

Failed checks menghasilkan error record yang actionable dan dapat diretur.

### FR-18: Video Library & Retention

Sistem menyediakan penyimpanan dan pengelolaan video.

Features:
- Video preview (selama file masih ada di R2).
- Video download.
- Search dan filter (kategori, source, mode, status).
- Sort by creation date.
- View original article, script, storyboard, prompt pack, dan production logs.
- Regenerate video.
- Menampilkan status retensi (tersedia/terhapus).

Retention:
- Video dihapus dari R2 setelah berhasil di-upload/terbit, atau setelah `retention_days` (default 3 hari) sebagai cadangan.
- Thumbnail kecil, metadata, script, storyboard, dan log tetap disimpan di database.
- Penghapusan dicatat (`deleted_at`); library tetap menampilkan metadata dan status.

### FR-19: Production Queue

Sistem menyediakan persistent job management berbasis PostgreSQL.

Requirements:
- Queue pending jobs.
- Proses job berdasarkan concurrency limit.
- Prioritas job.
- Retry failed jobs.
- Cancel pending jobs.
- Cegah duplicate processing (unique constraint per artikel + mode).
- Lease/heartbeat untuk mencegah dua worker memproses job yang sama.
- Recovery setelah worker restart.
- Database menjadi sumber kebenaran status pekerjaan.
- Klaim job menggunakan transaksi `FOR UPDATE SKIP LOCKED`.

### FR-20: Quota & Usage Management

Sistem mencatat pemakaian layanan free tier.

Usage categories:
- Gemini: jumlah request dan token.
- Workers AI: gambar yang dihasilkan.
- Edge TTS: jumlah karakter.
- R2: storage GB dan operasi.
- Northflank: estimasi pemakaian kredit ($ dari $20).
- Supabase: ukuran database dan bandwidth.
- Render: jumlah dan durasi render.

Controls:
- Daily video cap (default 10).
- Daily/monthly quota per provider.
- Maximum retry count.
- Maximum concurrent jobs.
- Kill switch produksi.
- Peringatan in-app saat pemakaian mendekati batas.
- Blokir job baru bila kuota kritis tercapai.

---

## 5. Non-Functional Requirements

### Performance
- RSS ingestion tidak menunggu video rendering.
- Proses berat dijalankan asynchronous melalui queue.
- Dashboard menggunakan pagination.
- API mendukung filtering dan sorting.
- Job processing memiliki concurrency limit.
- Render 1 video 45–90 detik ditargetkan selesai dalam 2–6 menit di job 1 vCPU / 2 GB.

### Reliability
- Persistent job status di database.
- Retry dengan exponential backoff.
- Idempotent processing (stage dapat diulang tanpa duplikasi data).
- Error logging terpusat.
- Recovery dari worker restart melalui lease.
- Provider timeout handling.
- Job manual tidak dihitung sebagai retry saat menunggu upload.

### Security
- API key disimpan di secret group Northflank / environment Vercel, tidak pernah diekspos ke frontend.
- Dashboard dilindungi Supabase Auth dan allowlist admin.
- RLS aktif pada seluruh tabel; service role hanya dipakai worker.
- Presigned URL R2 berumur pendek untuk upload/download.
- Validasi URL eksternal dan proteksi SSRF.
- Validasi file upload (MIME, ukuran, ffprobe) sebelum diproses.
- Batasi akses ke endpoint internal dan service key.

### Maintainability
- Pipeline modular (satu modul per tahap).
- Provider adapter terpisah (AI teks, gambar, TTS, storage).
- Prompt berversi di repository.
- Centralized error handling dan logging.
- Migrasi database version-controlled.
- Dokumentasi integrasi API.

### Scalability
- Tahap pipeline independen.
- Concurrency configurable.
- Persistent queue.
- External storage (R2).
- Provider abstraction untuk penggantian layanan.
- Horizontal scaling worker bila kuota/kredit memungkinkan.

### Free-tier Compliance
- Semua layanan berjalan dalam kuota gratis.
- Pemakaian tercatat dan dapat diaudit.
- Kill switch tersedia untuk menghentikan produksi.
- Tidak ada ketergantungan pada API berbayar.

---

## 6. Arsitektur Teknis

### 6.1 Core Technology Stack

| Layer | Technology |
|---|---|
| Worker & orchestration | Python service di **Northflank Sandbox** (always-on) |
| Scheduled jobs | Northflank jobs: `rss-poll` (cron), `render` (one-off) |
| Job queue | PostgreSQL queue di Supabase (`FOR UPDATE SKIP LOCKED`) |
| Database | Supabase PostgreSQL |
| Authentication | Supabase Auth + RLS |
| Media storage | Cloudflare R2 |
| Dashboard | Next.js + TypeScript di Vercel Hobby |
| AI text processing | Google Gemini API (free tier) |
| AI image generation | Cloudflare Workers AI (FLUX schnell), fallback AI Horde |
| Voice-over | Edge TTS, fallback Piper/Kokoro |
| Video composition | ffmpeg + libass (di job render Northflank) |
| Article extraction | trafilatura + feedparser |
| Background music | Pixabay Music (bebas royalti) |
| Repository & CI/CD | GitHub → deploy ke Northflank dan Vercel |

Semua layanan pihak ketiga diintegrasikan melalui provider adapter yang configurable.

### 6.2 Diagram Arsitektur

```
[RSS Sources]
      │  cron: rss-poll
      ▼
┌─────────────────────────────────────┐
│ Northflank worker (Python)          │
│ ingest → extract → dedupe → analyze │
│ → script → storyboard → assets      │
│ → TTS → subtitle → render → QC      │
└───────────────┬─────────────────────┘
                │ state & queue
                ▼
┌──────────────────────────┐      ┌──────────────────────┐
│ Supabase                 │◄────►│ Dashboard (Vercel)   │
│ Postgres + Auth + RLS    │      │ Next.js + TypeScript │
└──────────────────────────┘      └──────────────────────┘
                │ media
                ▼
┌──────────────────────────┐
│ Cloudflare R2            │
│ video, gambar, audio, srt│
└──────────────────────────┘

Provider eksternal: Gemini, Workers AI/AI Horde, Edge TTS, Pixabay Music
```

### 6.3 Orkestrasi & Queue

- **Service `worker`** (always-on, 0.5 vCPU / 1 GB): menjalankan loop klaim job dari Postgres, mengeksekusi tahap pipeline, menulis hasil dan log, lalu mengubah status job.
- **Job `rss-poll`** (cron): memicu polling RSS sesuai interval dan menangani retry ringan.
- **Job `render`** (one-off, 1 vCPU / 2 GB): dipicu worker saat tahap rendering; menulis MP4 final ke R2.
- **Lease**: setiap job yang diklaim memiliki `lease_owner` dan `lease_expires_at`; jika worker mati, lease kedaluwarsa dan job dapat diklaim ulang.
- **Concurrency**: dibatasi via setting (default 1 render, 3 job analisis).
- **Idempotency**: setiap stage memeriksa status dan hasil sebelumnya sebelum menulis.
- **Scheduler**: cron Northflank untuk `rss-poll`; tick retry ditangani worker loop.

### 6.4 Modul Pipeline

WF-01: RSS Source Manager  
WF-02: Article Collector & Extractor  
WF-03: AI Article Analyzer  
WF-04: AI Script & Storyboard Generator (termasuk prompt pack)  
WF-05: Asset Generator (auto) / Manual Clip Validator (semi-auto)  
WF-06: Voice-over & Subtitle Generator  
WF-07: Video Composer & Renderer  
WF-08: Quality Control  
WF-09: Library, Retention & Publishing Integration

Setiap modul harus dapat dieksekusi dan dipulihkan secara independen.

### 6.5 Provider Adapters

- `TextAIProvider` — Gemini (default).
- `ImageProvider` — Workers AI (default), AI Horde (fallback).
- `TTSProvider` — Edge TTS (default), Piper/Kokoro (fallback).
- `ExtractionProvider` — trafilatura (default), fallback eksternal gratis.
- `StorageProvider` — R2 (S3-compatible).
- `Notifier` — in-app notification (tanpa layanan tambahan).

### 6.6 Prompt Versioning

- Semua prompt disimpan di repository dengan versi (`prompts/v1/...`).
- Setiap hasil AI mencatat `prompt_version` dan `model`.
- Perubahan prompt tidak menimpa hasil lama.

### 6.7 Secrets & Environments

- Northflank secret groups untuk worker dan jobs.
- Vercel environment variables untuk dashboard (hanya kunci publik/anon).
- Supabase service role hanya di worker; dashboard memakai anon key + RLS.
- R2 credentials hanya di worker dan API route server-side untuk presigned URL.

---

## 7. Database Requirements

### 7.1 Daftar Tabel

1. `rss_sources`
2. `articles`
3. `article_analysis`
4. `video_scripts`
5. `video_jobs`
6. `video_scenes`
7. `media_assets`
8. `generated_videos`
9. `workflow_logs`
10. `provider_usage`
11. `app_settings`

### 7.2 Ringkasan Kolom Penting

**rss_sources**
- `id` uuid pk, `name`, `feed_url` unique, `website_url`, `category`, `language`
- `polling_interval_minutes`, `enabled`, `health_status`
- `last_synced_at`, `last_error`, `created_at`, `updated_at`

**articles**
- `id` uuid pk, `source_id` fk
- `title`, `author`, `published_at`, `canonical_url` unique, `normalized_url` unique
- `content_hash` (indexed), `description`, `full_content`, `featured_image_url`
- `website_name`, `category`, `language`
- `extraction_status`, `extraction_method`, `extraction_error`
- `discovered_at`, `extracted_at`, `created_at`, `updated_at`

**article_analysis**
- `id` uuid pk, `article_id` fk unique
- `model`, `prompt_version`, `topic`, `summary`
- `main_facts` jsonb, `entities` jsonb, `dates_numbers` jsonb
- `story_angle`, `quality_score`, `eligibility_score`, `eligibility_status`
- `estimated_duration_seconds`, `duplicate_story_of` fk nullable
- `raw_response` jsonb, `created_at`

**video_scripts**
- `id` uuid pk, `article_id` fk, `job_id` fk
- `language`, `tone`, `version`
- `hook`, `context`, `main_story`, `supporting_facts`, `closing`, `full_text`
- `word_count`, `estimated_duration_seconds`
- `status` (draft/approved/rejected), `approved_by`, `approved_at`
- `created_at`, `updated_at`

**video_jobs**
- `id` uuid pk, `article_id` fk, `script_id` fk
- `production_mode` enum (`auto`, `manual_clips`)
- `status` enum, `current_stage`, `progress`
- `priority`, `retry_count`, `max_retries`, `last_error`
- `lease_owner`, `lease_expires_at`
- `manual_deadline_at` nullable
- `estimated_usage` jsonb
- `created_at`, `updated_at`, `started_at`, `completed_at`, `cancelled_at`

**video_scenes**
- `id` uuid pk, `job_id` fk, `scene_order`
- `duration_seconds`, `narration`, `subtitle_text`
- `visual_type` enum (`ai_image`, `motion_graphic`, `manual_clip`)
- `visual_prompt`, `negative_prompt`, `motion_preset`, `transition`
- `prompt_pack` jsonb
- `asset_id` fk nullable, `generation_status`
- `manual_asset_status` enum (`pending`, `uploaded`, `validated`, `rejected`)
- `manual_asset_error`
- `created_at`, `updated_at`
- unique(`job_id`, `scene_order`)

**media_assets**
- `id` uuid pk, `job_id` fk, `scene_id` fk nullable
- `type` enum (`ai_image`, `motion_graphic`, `manual_clip`, `voiceover`, `subtitle`, `music`, `thumbnail`)
- `source` enum (`ai_generated`, `manual_upload`, `stock_music`, `template`)
- `storage_key`, `mime_type`, `size_bytes`, `width`, `height`, `duration_seconds`
- `checksum`, `license_info` jsonb, `provider`, `status`
- `created_at`, `deleted_at`

**generated_videos**
- `id` uuid pk, `job_id` fk unique, `article_id` fk
- `storage_key`, `thumbnail_key`
- `duration_seconds`, `width`, `height`, `fps`, `file_size_bytes`
- `qc_status`, `qc_details` jsonb
- `published_at`, `publish_target`
- `deleted_at`, `created_at`

**workflow_logs**
- `id` uuid pk, `job_id` nullable, `article_id` nullable
- `stage`, `level`, `message`, `details` jsonb
- `provider`, `duration_ms`, `created_at`

**provider_usage**
- `id` uuid pk, `provider`, `usage_type`, `units`, `unit_label`
- `estimated_cost_usd`, `job_id` nullable, `metadata` jsonb, `recorded_at`

**app_settings**
- `key` pk, `value` jsonb, `updated_at`
- Contoh: `default_production_mode`, `approval_required`, `language`, `tone`, `retention_days`, `daily_video_cap`, `concurrency`, `kill_switch`, `quota_limits`.

### 7.3 Aturan Umum

- UUID primary keys.
- Foreign key relationships dengan aturan delete yang jelas.
- Created/updated timestamps.
- Indexed lookup columns (status, created_at, source_id, job_id).
- Unique deduplication constraints.
- JSONB untuk output AI terstruktur.
- Explicit job statuses.
- Error dan retry metadata.
- Migrasi database version-controlled di `supabase/migrations`.

---

## 8. Dashboard Requirements

### 8.1 Main Navigation

- Overview
- RSS Sources
- Articles
- Production Queue
- Manual Upload (detail job semi-auto)
- Video Library
- Failed Jobs
- AI Settings
- Video Settings
- Cost & Usage (Quota)
- Workflow Logs

### 8.2 Overview Dashboard

Display:
- Total RSS sources.
- Total articles collected.
- Eligible articles.
- Videos completed.
- Videos processing.
- Jobs waiting manual upload.
- Failed jobs.
- Queue waiting.
- Daily production vs target.
- Pemakaian kuota per provider (Gemini, Workers AI, TTS, R2, Northflank).
- Recent production activity.

### 8.3 RSS Sources Page

Menampilkan nama, URL, kategori, bahasa, health, polling interval, last synchronization, dan aksi enable/disable.

### 8.4 Articles Page

Menampilkan judul, source, kategori, tanggal terbit, extraction status, eligibility, mode produksi, dan production status.

### 8.5 Production Queue Page

Menampilkan job ID, judul artikel, mode, stage saat ini, progress, retry count, waiting upload count, estimasi kuota, dan aksi (retry, cancel, buka detail).

### 8.6 Manual Upload Page

- Storyboard grid per scene.
- Prompt pack dengan tombol copy per scene dan export JSON.
- Spesifikasi klip (durasi, resolusi, fps, format).
- Upload slot per scene dengan preview dan status validasi.
- Pesan error actionable per scene.
- Tombol "Selesaikan Upload" untuk melanjutkan job.

### 8.7 Video Library Page

Menampilkan thumbnail, judul, source, durasi, mode, tanggal, status, preview/download (bila file tersedia), link artikel/script/storyboard, dan status retensi.

### 8.8 Settings Pages

- **AI Settings:** model, prompt version, tone, bahasa, approval required.
- **Video Settings:** mode default, durasi target, bitrate, template motion graphics, musik, subtitle style, retention days.
- **Cost & Usage:** pemakaian per provider, limit harian/bulanan, kill switch.

### 8.9 Failed Jobs Page

Menampilkan job gagal, stage, error, retry count, waktu, dan aksi retry manual.

### 8.10 Workflow Logs Page

Log transisi status per job/article dengan filter stage, level, dan provider.

---

## 9. Workflow dan State Management

### 9.1 Article Lifecycle

```
discovered → extracting → extracted → analyzing → eligible/rejected → queued
```

Failure states: `extraction_failed`, `analysis_failed`, `duplicate`.

### 9.2 Video Job Lifecycle

**Full Auto:**
```
queued → analyzing → script_generating → storyboard_generating
→ awaiting_review → asset_generating → audio_generating
→ rendering → quality_check → completed
```

**Semi Auto:**
```
queued → analyzing → script_generating → storyboard_generating
→ awaiting_review → awaiting_manual_assets → manual_assets_ready
→ assembling → audio_generating → rendering → quality_check → completed
```

Failure state:
- `failed`
- `retry_scheduled`
- `cancelled`

Status scene manual: `pending`, `uploaded`, `validated`, `rejected`.

Setiap transisi status wajib dicatat di `workflow_logs`.

### 9.3 Retry Policy

- Maximum retries configurable per stage.
- Exponential backoff.
- Provider-specific retry policy.
- Klasifikasi permanent vs transient failure.
- Manual retry capability dari dashboard.
- Error permanen tidak diretur tanpa batas.
- Menunggu upload manual bukan retry.

### 9.4 Lease & Recovery

- Worker mengklaim job dengan lease dan heartbeat.
- Lease kedaluwarsa → job dapat diklaim worker lain.
- Job yang terhenti melanjutkan dari stage terakhir yang tersimpan.
- Render job yang gagal dapat diulang tanpa mengulang analisis/script.

---

## 10. Approval dan Human Review

Konfigurasi awal: review sebelum produksi mahal.

Approval stages:
1. Article eligibility review.
2. Script & storyboard approval (termasuk prompt pack semi-auto).
3. Optional final video approval.

Admin dapat:
- Approve.
- Reject.
- Edit script.
- Edit storyboard/prompt.
- Request regeneration.
- Skip article.
- Retry failed stages.
- Mengubah mode produksi sebelum tahap aset.

Approval settings configurable (`approval_required`); jika dimatikan, artikel eligible langsung masuk queue produksi.

---

## 11. Fase Implementasi

### Phase 1: Foundation
- Struktur monorepo (`apps/web`, `worker`, `supabase/migrations`, `prompts`, `.github`).
- Setup Supabase: schema, migrasi, Auth, RLS, RPC klaim job.
- Setup R2 bucket dan lifecycle policy.
- Skeleton worker Python + Dockerfile + deploy Northflank.
- Skeleton dashboard Next.js + deploy Vercel.
- CI/CD GitHub → Northflank/Vercel.

Acceptance criteria:
- Worker dapat klaim job dummy dari Postgres.
- Dashboard dapat login dan membaca data.
- Migrasi dapat dijalankan ulang dengan aman.

### Phase 2: RSS & Article Infrastructure
- CRUD RSS source, validasi feed, health.
- Cron `rss-poll`, polling per interval.
- Historical import.
- Ekstraksi trafilatura.
- Deduplikasi dan near-duplicate flag.
- Logging ingestion.

Acceptance criteria:
- Beberapa RSS source dapat dikonfigurasi.
- Artikel historis dapat diimpor sesuai ketersediaan sumber.
- Artikel baru terdeteksi otomatis.
- Duplikat tidak masuk dua kali.
- Kegagalan ekstraksi tercatat.

### Phase 3: AI Content Engine
- Integrasi Gemini dengan structured output.
- Analisis artikel dan eligibility.
- Script generation dan versi.
- Storyboard generation dan validasi.
- Prompt pack semi-auto.
- UI review/approval.

Acceptance criteria:
- Artikel eligible menghasilkan script individual.
- Script dan storyboard mengikuti struktur wajib.
- Output tidak valid ditolak/diregenerasi.
- Sumber asli tetap terlacak.

### Phase 4: Full Auto Media Pipeline
- Generate gambar AI + fallback.
- Motion graphics template.
- Edge TTS + word boundary.
- Subtitle SRT/ASS.
- Musik latar.
- ffmpeg render 9:16.
- QC ffprobe.
- Upload R2 + library.

Acceptance criteria:
- MP4 lengkap dapat dihasilkan otomatis.
- Format 9:16, 1080 × 1920, 45–90 detik.
- Audio dan subtitle tersinkron.
- Video tampil di library.

### Phase 5: Semi Auto Mode
- Prompt pack UI + export.
- Presigned upload per scene.
- Validasi klip (ffprobe) dan normalisasi.
- Status upload dan re-upload.
- Finalize upload + auto-resume.
- Assembly dengan TTS/subtitle/musik/render.
- QC klip manual.

Acceptance criteria:
- User dapat mengunggah klip per scene dan melihat status validasi.
- Job berhenti dan melanjutkan tanpa kehilangan state.
- Klip invalid ditolak dengan error actionable.
- Video final semi-auto lolos QC.

### Phase 6: Reliability, Quota & Dashboard Completion
- Lease/retry/backoff penuh.
- Failed jobs dan manual retry.
- Provider usage tracking dan limit.
- Kill switch.
- Overview, settings, logs, cost & usage.
- Retensi dan penghapusan video.

Acceptance criteria:
- Job gagal teridentifikasi dan dapat diretur.
- Job selesai tidak terduplikasi.
- Pemakaian kuota tercatat dan kill switch berfungsi.
- Interupsi worker tidak menghilangkan state.
- Dashboard menampilkan kondisi pipeline sebenarnya.

---

## 12. MVP Scope

### Included
- Multiple RSS sources.
- Historical import sesuai ketersediaan sumber.
- Automatic monitoring.
- Full article extraction.
- Deduplication.
- AI article analysis dan eligibility.
- AI script generation.
- Storyboard generation.
- Dua mode produksi (full auto & semi auto manual clips).
- AI image generation + motion graphics.
- Manual clip upload, validasi, dan assembly.
- AI voice-over.
- Subtitle generation.
- Vertical video rendering 9:16.
- Quality checks.
- Video library dengan retensi.
- Production queue persisten.
- Error handling dan retry.
- Quota & usage monitoring.
- Dashboard lengkap.

### Excluded from Initial MVP
- Automatic social media publishing (integrasi AutoPost menyusul).
- Multi-user collaboration dan advanced permissions.
- Monetization.
- Automated channel management.
- Long-form video.
- Multiple videos dari satu artikel.
- Stock footage, editorial image, dan AI video generation.
- Fully autonomous editorial decisions tanpa review configurable.

---

## 13. Keputusan Produk

| Decision | V1 |
|---|---|
| Production model | One article = one video |
| Production modes | Full Auto & Semi Auto (manual clips) |
| Visual style | AI images (animated) + motion graphics |
| Stock footage / AI video | Tidak digunakan |
| Format | Vertical 9:16, 1080 × 1920, 30 fps |
| Duration | 45–90 detik |
| AI text engine | Google Gemini (free tier) |
| AI image engine | Cloudflare Workers AI (FLUX), fallback AI Horde |
| Voice-over | Edge TTS, fallback Piper/Kokoro |
| Video composition | ffmpeg + libass |
| Worker host | Northflank Sandbox |
| Database & queue | Supabase PostgreSQL |
| Storage | Cloudflare R2 |
| Dashboard | Next.js + TypeScript di Vercel Hobby |
| Article processing | Full article extraction (trafilatura) |
| Initial import | Artikel historis yang dapat diakses |
| Approval | Review script/storyboard (configurable) |
| Language | Configurable (default Indonesia) |
| Target volume | 5–10 video/hari |
| Distribution | Future integration dengan AutoPost |

---

## 14. Definition of Done

MVP dianggap selesai ketika:

1. Administrator dapat menambahkan multiple RSS sources.
2. Sistem dapat mengimpor artikel historis yang dapat diakses.
3. Sistem otomatis mendeteksi artikel baru.
4. Artikel diekstrak dan dideduplikasi.
5. Gemini dapat menganalisis dan mengklasifikasi artikel.
6. Artikel eligible dapat menghasilkan script orisinal.
7. Script dapat menghasilkan storyboard terstruktur.
8. Mode full auto dapat menghasilkan gambar AI + motion graphics.
9. Mode semi auto dapat menghasilkan prompt pack dan menerima upload klip per scene.
10. Klip manual tervalidasi dan job dapat berhenti/melanjutkan tanpa kehilangan state.
11. Sistem menghasilkan narasi dan subtitle yang tersinkron.
12. Video 9:16 lengkap dapat dirender dan lolos QC.
13. Video disimpan dan dapat diakses di library (dengan kebijakan retensi).
14. Job produksi memiliki status persisten dan lease.
15. Job gagal dapat diretur dari dashboard.
16. Pemakaian kuota dan estimasi kredit tercatat.
17. Kill switch berfungsi menghentikan produksi.
18. Dashboard menampilkan kondisi pipeline yang sebenarnya.

**Final Product Objective:**

Membangun platform produksi konten otomatis yang andal, 100% cloud dan free-tier, yang mengubah artikel RSS yang dapat diakses menjadi video pendek vertikal orisinal — dengan pilihan produksi visual full auto berbasis gambar AI atau semi auto dengan klip manual — serta kontrol, keterlacakan, dan pemantauan kuota yang memadai.

---

## 15. Risiko, Batasan & Asumsi Free Tier

| Risiko/Batasan | Dampak | Mitigasi |
|---|---|---|
| Northflank Sandbox butuh kartu terdaftar | Onboarding terhambat bila tidak ada kartu | Set budget guard; pantau estimasi kredit |
| Kredit Northflank $20/bulan | Worker + render terbatas | Worker 0.5 vCPU/1 GB; render di job 1 vCPU/2 GB; concurrency 1 |
| Supabase free bisa pause saat idle | Dashboard/queue tidak tersedia | Worker always-on melakukan aktivitas rutin |
| Gemini free tier rate limit & data training | Analisis gagal saat limit | Pacing, retry, batas harian, fallback model |
| Workers AI neuron harian terbatas | Gambar gagal | Batasi hingga 12 gambar/video; fallback AI Horde |
| Edge TTS unofficial | Layanan bisa berubah | Adapter fallback Piper/Kokoro |
| R2 10 GB | Storage penuh | Hapus video setelah terbit; lifecycle policy; monitor |
| Vercel Hobby non-komersial | Batasan penggunaan | Gunakan untuk MVP/personal; upgrade bila komersial |
| Free tier dapat berubah | Biaya/limit berubah | Provider adapter; usage tracking; kill switch |
| Kualitas visual gambar AI | Hasil kurang sinematik | Motion presets, prompt konsisten, opsi semi-auto |
| Konten & lisensi | Pelanggaran hak cipta | Script orisinal, atribusi sumber, musik bebas royalti, cek sensitif |
| Upload manual tidak selesai | Job menggantung | Deadline opsional, pengingat in-app, cancel job |

---

## 16. Glosarium

- **Job** — unit pekerjaan produksi video untuk satu artikel.
- **Scene** — potongan storyboard dengan durasi, narasi, subtitle, dan visual.
- **Prompt pack** — paket instruksi visual per scene untuk produksi manual.
- **Full Auto** — mode produksi visual sepenuhnya otomatis.
- **Semi Auto** — mode produksi dengan klip visual dibuat manual oleh pengguna.
- **Lease** — hak sementara worker untuk memproses job.
- **Kill switch** — tombol untuk menghentikan seluruh produksi.
- **Free-tier compliance** — kondisi pemakaian layanan tetap dalam kuota gratis.
