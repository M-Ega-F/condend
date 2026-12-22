# Penerapan perbaikan keamanan

1. Verifikasi identitas pemilik setiap akun di daftar `admin_emails`.
   Akun lama yang dibuat tanpa konfirmasi email memerlukan pemeriksaan manual.
2. Di Supabase produksi, nonaktifkan pendaftaran publik dan aktifkan konfirmasi
   email. Pengaturan `supabase/config.toml` berlaku untuk lingkungan lokal.
3. Cadangkan database, tinjau migrasi `20261222090006_verified_admin.sql`,
   lalu terapkan melalui prosedur migrasi Supabase yang biasa digunakan.
4. Uji login admin terverifikasi dan akun biasa di staging. Uji akses dashboard
   dan API serta pastikan akun biasa ditolak.
5. Deploy worker dan web setelah migrasi berhasil. Uji satu render di GitHub
   Actions dan periksa hasil di R2 serta status di Supabase.

Workflow deployment memeriksa SHA `main` terhadap hasil CI sebelum memicu
Northflank. Build masih menggunakan nama branch di Northflank, sehingga perubahan
branch setelah pemeriksaan dapat memengaruhi commit yang dibangun. Untuk jaminan
penuh, gunakan deployment berdasarkan SHA apabila konfigurasi Northflank mendukungnya.

Worker mencoba kembali pengiriman render yang belum memiliki lease setelah lima
menit, paling banyak lima kali dengan jarak 15 menit. Jika tetap tertunda,
periksa log worker dan GitHub Actions lalu jalankan workflow Render video
secara manual dengan UUID job.
