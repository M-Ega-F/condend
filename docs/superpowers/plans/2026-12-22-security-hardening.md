# Security Hardening Implementation Plan

> Panduan pelaksanaan bertahap. Centang langkah setelah bukti verifikasi tersedia.

**Goal:** Mengurangi risiko akses admin ilegal, kebocoran token, SSRF, manipulasi prompt, dan kompromi rantai pasok.

**Architecture:** Pertahankan pemisahan dashboard, worker, dan Supabase. Terapkan kontrol pada batas autentikasi, koneksi jaringan, filesystem, dan input AI. Validasi setiap tahap dengan pengujian regresi sebelum deployment.

**Tech Stack:** Next.js/TypeScript, Supabase/Postgres, Python, GitHub Actions, Docker, Northflank.

**Spec:** Lima tahap yang diminta pengguna dan laporan audit keamanan dalam percakapan ini.

## Batas pelaksanaan

- Jangan menaruh token, email admin nyata, atau isi artikel sensitif dalam laporan dan fixture.
- Audit produksi menggunakan akses yang sah. Perubahan konfigurasi produksi, rotasi kredensial, dan deployment memerlukan otorisasi operasional tersendiri.
- Uji keamanan dengan server lokal atau staging terisolasi. Gunakan data sintetis.
- Catat hasil tiap tahap, risiko tersisa, dan prosedur rollback sebelum promosi.

## Fokus peninjauan

1. Email admin belum terdaftar saat pendaftaran publik aktif.
2. Redirect ke origin lain atau resolusi DNS berubah setelah validasi.
3. Musik lokal melalui symlink atau respons tanpa batas ukuran.
4. Artikel berisi instruksi palsu yang meniru pesan sistem.
5. Branch berubah setelah CI sukses dan sebelum deployment.

## Tahap 1 — Amankan autentikasi

### Tugas 1.1 — Verifikasi konfigurasi dan akun

**Files:** `supabase/config.toml`, `apps/web/src/lib/auth.ts`, `apps/web/src/lib/api-auth.ts`.

- [ ] Catat pengaturan signup, konfirmasi email, dan penyedia identitas di Supabase produksi melalui dashboard dengan akses sah. Simpan hasil tanpa rahasia.
- [ ] Cocokkan daftar `admin_emails` dengan akun aktif dan email terverifikasi. Catat akun tak dikenal untuk investigasi.
- [ ] Tentukan kebijakan akun admin. Untuk aplikasi khusus admin, nonaktifkan signup publik dan aktifkan verifikasi email sesuai kemampuan penyedia. Selaraskan konfigurasi lokal dan produksi melalui perubahan yang ditinjau.
- [ ] Uji akun admin terverifikasi, pengguna biasa, pengguna anonim, dan email admin yang belum terverifikasi di staging. Pastikan akses hanya diberikan kepada admin yang sah.

### Tugas 1.2 — Periksa RLS dan fungsi SQL

**Files:** `supabase/migrations/20261221090002_functions_queue.sql`, `supabase/migrations/20261221090003_rls_policies.sql`, migrasi fase 2–4. Buat migrasi baru jika perlu perubahan produksi.

- [ ] Inventarisasi tabel, kebijakan RLS, grant, dan fungsi SECURITY DEFINER pada skema yang terpasang.
- [ ] Tambahkan pengujian SQL untuk akses anon, authenticated non-admin, admin, dan service role. Pastikan non-admin tidak dapat membaca/menulis tabel operasional atau menjalankan fungsi antrean.
- [ ] Periksa `is_admin()`, identitas yang dipercaya, search_path, dan hak perubahan `admin_emails`. Perkuat pemeriksaan identitas terverifikasi bila dibutuhkan.
- [ ] Jalankan pengujian pada database lokal dan staging. Catat hasil serta migrasi rollback yang aman.

## Tahap 2 — Amankan worker

### Tugas 2.1 — Redirect dan token

**Files:** `worker/src/condend_worker/net.py`, `worker/tests/test_net_security.py` (baru).

- [ ] Tulis tes server lokal yang mengalihkan permintaan berautentikasi ke origin berbeda. Pastikan token tidak sampai ke origin tujuan.
- [ ] Jalankan `uv run --project worker pytest worker/tests/test_net_security.py` dan pastikan tes baru gagal sebelum perbaikan.
- [ ] Tolak redirect lintas origin untuk permintaan berautentikasi, termasuk perubahan skema atau port. Batasi endpoint penerima token pada konfigurasi yang dipercaya.
- [ ] Uji redirect origin sama, lintas origin, dan HTTPS ke HTTP. Jalankan ulang tes hingga lulus.

### Tugas 2.2 — SSRF dan file lokal

**Files:** `worker/src/condend_worker/ingest/fetch.py`, `worker/src/condend_worker/media/music.py`, `worker/tests/test_ingest_fetch.py`, `worker/tests/test_media_motion_music.py`, `apps/web/src/lib/media-storage.ts`.

- [ ] Tambahkan tes untuk loopback, IPv4/IPv6 privat, alamat link-local, redirect privat, dan perubahan hasil DNS antara validasi dan koneksi.
- [ ] Ikat koneksi ke alamat publik yang telah divalidasi sambil mempertahankan verifikasi TLS dan hostname. Validasi setiap redirect dan perhitungkan proxy lingkungan.
- [ ] Gunakan jalur pengambilan aman untuk musik. Batasi file musik lokal ke direktori aset yang dikonfigurasi; periksa path aktual dan symlink.
- [ ] Tambahkan tes traversal dan symlink untuk penyimpanan lokal dashboard; verifikasi path aktual sebelum membuka file.
- [ ] Jalankan tes terkait dan verifikasi akses publik yang sah tetap berfungsi.

### Tugas 2.3 — Batasi ukuran saat membaca

**Files:** `worker/src/condend_worker/net.py`, `worker/src/condend_worker/media/music.py`, `worker/tests/test_net_security.py`.

- [ ] Tulis tes respons tanpa Content-Length, ukuran melebihi batas, respons error besar, dan unduhan normal.
- [ ] Tambahkan batas byte pada pembacaan bertahap untuk respons sukses dan error. Tolak Content-Length yang melebihi batas lebih awal.
- [ ] Gunakan batas 30 MiB untuk musik dan batas sesuai jenis respons untuk pemanggil lain. Pastikan stream ditutup saat gagal.
- [ ] Jalankan tes hingga lulus dan periksa penggunaan memori pada fixture lokal.

## Tahap 3 — Amankan AI pipeline

### Tugas 3.1 — Isolasi konten RSS

**Files:** `worker/src/condend_worker/ai/prompts.py`, `worker/src/condend_worker/ai/prompts/v1/`, `worker/src/condend_worker/pipeline/ai_content.py`, `worker/tests/test_ai_prompt_security.py` (baru).

- [ ] Buat fixture artikel dengan instruksi palsu, penutup delimiter, dan permintaan mengabaikan aturan.
- [ ] Pisahkan instruksi sistem dari data artikel. Serialisasikan artikel sebagai data terstruktur dan nyatakan bahwa instruksi di dalamnya tidak boleh dijalankan.
- [ ] Uji bahwa semua tahap tetap mengirim aturan sistem, membatasi panjang artikel, dan memvalidasi skema keluaran.
- [ ] Evaluasi hasil dengan fixture adversarial dan artikel normal di staging. Tinjau fakta serta pertahankan persetujuan editorial untuk hasil meragukan.

### Tugas 3.2 — Tinjau layanan eksternal

**Files:** `worker/src/condend_worker/ai/gemini.py`, `worker/src/condend_worker/media/images.py`, `worker/README.md`.

- [ ] Inventarisasi data yang dikirim ke Gemini, Cloudflare, dan fallback Pollinations, termasuk prompt di URL.
- [ ] Tinjau kebijakan retensi, persetujuan penggunaan data, dan kebutuhan fallback. Dokumentasikan tujuan serta data yang boleh dikirim.
- [ ] Minimalkan atau redaksi data sensitif sebelum pengiriman. Sediakan opsi menonaktifkan fallback bila kebijakan melarangnya.
- [ ] Uji dengan HTTP mock bahwa data sensitif sintetis tidak dikirim dan fallback yang dinonaktifkan tidak dipanggil.

## Tahap 4 — Amankan supply chain

### Tugas 4.1 — Pin dan verifikasi dependency

**Files:** `.github/workflows/ci.yml`, `.github/workflows/deploy-worker.yml`, `pnpm-lock.yaml`, `worker/uv.lock`, `worker/Dockerfile`.

- [ ] Verifikasi asal dan advisory versi paket yang terkunci, termasuk dependency transitif. Periksa lifecycle script dan indikator paket berbahaya dalam lingkungan terisolasi.
- [ ] Pin GitHub Actions ke SHA commit penuh yang diverifikasi dari repositori resmi. Tambahkan komentar versi untuk pemeliharaan.
- [ ] Pin image dasar Python dan uv ke digest yang diverifikasi. Catat versi dan prosedur pembaruan.
- [ ] Pertahankan instalasi frozen. Jalankan CI pada perubahan lockfile dan image; tinjau hasil sebelum merge.

### Tugas 4.2 — Deploy hasil CI yang tepat

**Files:** `.github/workflows/deploy-worker.yml`, `.github/workflows/ci.yml`, `README.md`.

- [ ] Catat SHA dari `github.event.workflow_run.head_sha` untuk event CI sukses. Batasi ke push pada main dari repositori yang sama.
- [ ] Periksa dukungan Northflank untuk build commit tertentu. Gunakan SHA atau image immutable hasil CI; jika tidak didukung, hentikan deployment ketika SHA target tidak cocok.
- [ ] Definisikan perilaku dispatch manual dengan verifikasi CI untuk SHA target.
- [ ] Uji dua push berurutan di staging. Pastikan hanya artefak yang lulus CI dapat terpasang dan catat SHA/digest yang terdeploy.

## Tahap 5 — Verifikasi

### Tugas 5.1 — Jalankan pemeriksaan

- [ ] Jalankan `pnpm web:lint`, `pnpm web:typecheck`, dan `pnpm web:build` dari root.
- [ ] Jalankan `uv run --project worker ruff check worker` dan `uv run --project worker pytest`.
- [ ] Jalankan tes regresi keamanan untuk RLS, redirect, DNS, symlink, batas unduhan, dan prompt injection. Catat tes yang memerlukan database staging.
- [ ] Tinjau `git diff` untuk perubahan tak terkait, rahasia, skrip baru, dan perubahan koneksi keluar. Periksa kembali versi dependency dan pin CI.

### Tugas 5.2 — Latihan staging

- [ ] Siapkan backup staging dan catat SHA/digest sebelumnya. Uji pemulihan pada lingkungan terisolasi.
- [ ] Deploy artefak yang lulus CI. Uji login admin, penolakan non-admin, ingestion, AI, render, dan akses media.
- [ ] Lakukan rollback ke versi sebelumnya di staging dan verifikasi kesehatan layanan serta data.
- [ ] Dokumentasikan bukti hasil, risiko tersisa, dan keputusan kesiapan produksi. Promosi produksi dilakukan setelah persetujuan operasional.
