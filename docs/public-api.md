# API Publik Condend

API tersedia di `/api/v1`. Buka `/api-docs` untuk Swagger UI atau
`/api-docs/openapi.json` untuk spesifikasi OpenAPI. Halaman dokumentasi dapat dibuka tanpa login.
Endpoint data memerlukan API key.

## Mengaktifkan akses

1. Terapkan migrasi Supabase sampai `20261223090001_public_api.sql`.
2. Isi `NEXT_PUBLIC_SUPABASE_URL`, key publik Supabase yang sudah dipakai dashboard, dan
   `SUPABASE_SERVICE_ROLE_KEY` pada server web. Simpan service role sebagai secret server.
3. Admin masuk ke `/developer` dan memberi izin API pada UUID akun Supabase yang sudah terkonfirmasi.
   Admin memiliki seluruh izin. Fitur pengaturan, biaya, log, dan penghapusan video memerlukan admin.
4. Pengguna masuk melalui `/login?next=/developer`, memilih izin yang dimiliki, lalu membuat key.
   Key ditampilkan sekali, berlaku 90 hari, dan dapat dicabut dari halaman yang sama.

Pendaftaran akun mengikuti kebijakan Supabase yang sudah ada. API key memberi akses ke data
bersama sesuai izin yang diberikan admin. Pencabutan izin atau key berlaku pada permintaan berikutnya.

## Contoh

```bash
curl "$BASE_URL/api/v1/articles?limit=20&offset=0" \
  -H "Authorization: Bearer $CONDEND_API_KEY"

curl -X POST "$BASE_URL/api/v1/jobs" \
  -H "Authorization: Bearer $CONDEND_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: create-job-001" \
  -d '{"article_id":"00000000-0000-0000-0000-000000000001"}'
```

Gunakan `Idempotency-Key` unik sepanjang 8–128 karakter untuk operasi perubahan biasa.
Ulangi dengan key dan body yang sama bila respons terputus. Respons 409 dapat berarti operasi
masih berjalan atau key dipakai untuk permintaan berbeda. Periksa status sebelum membuat key baru.
Tiket unggah memakai `upload_id` tersendiri dan diselesaikan melalui endpoint `complete`.

## Cakupan

- Sumber RSS, pengambilan dan impor, artikel, serta analisis.
- Script, storyboard, antrean, approval, retry, pembatalan, dan produksi ulang.
- Scene, aset, unggahan klip manual ke R2, serta tautan unduhan video sementara.
- Kuota, penggunaan, log, pengaturan AI, WhatsApp, dan retensi R2 untuk admin.

Daftar metode, field, dan izin tersedia di Swagger. Permintaan daftar mendukung `limit` 1–100
dan `offset` nonnegatif. Scene dan aset memerlukan `job_id` atau menggunakan jalur job.
API membatasi 120 permintaan per menit per key. Respons 429 menyertakan `Retry-After`.
Respons 401 berarti key tidak berlaku dan 403 berarti izin tidak mencukupi.

## Unggahan klip

Panggil `POST /jobs/{id}/scenes/{sceneId}/uploads` dengan `filename` dan `size` dalam byte.
Unggah file ke `upload_url` menggunakan PUT dan header yang dikembalikan. Panggil
`POST /jobs/{id}/scenes/{sceneId}/uploads/{uploadId}/complete` dengan key yang sama.
Setelah semua klip siap, panggil `POST /jobs/{id}/finalize` dengan Idempotency-Key.
Worker tetap memvalidasi klip sebelum produksi.

## Pemeriksaan

Jalankan `pnpm --filter web test:api`, lint, dan typecheck. Jalankan
`supabase/tests/public_api.sql` pada database uji yang sudah dimigrasi.
Uji Swagger, pencabutan key, dan unggahan R2 di staging sebelum mengaktifkan integrasi produksi.
