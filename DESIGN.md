# DESIGN.md: Condend Dashboard

Arah visual yang dipilih pemilik produk: **Meja redaksi terang** (Light newsroom desk).

> Reading this as: internal operations desk for a solo-run RSS-to-video pipeline, in a light editorial newsroom language, dial ENERGY 1 / RHYTHM 2 / MOTION 1.

## Tiga Dial

| Dial | Nilai | Arti di dashboard ini |
|---|---|---|
| ENERGY | 1 | Tenang dan padat. Tidak ada ilustrasi dekoratif, gradien, atau warna yang berteriak. Kejutan datang dari tipografi dan angka nyata. |
| RHYTHM | 2 | Ritme baca yang konsisten dengan beberapa jeda struktural: kepala surat, lead utama, blok perhatian di samping, pita angka, lalu dua kolom daftar. |
| MOTION | 1 | Hanya umpan balik hover, focus, dan pergantian tema. Tidak ada animasi masuk, parallax, atau pulse berulang. |

## Identitas

- **Motif:** kepala surat kabar (masthead) dengan garis ganda tebal-tipis di bawah nama Condend, dan judul artikel yang ditulis dengan serif redaksi. Motif ini diulang di halaman login dan akses ditolak agar terasa satu produk.
- **Alasan:** Condend mengubah artikel RSS menjadi video berita. Bahasa visual meja redaksi menghubungkan bentuk (judul, teras, indeks, log) dengan isi produk, bukan sekadar "dashboard gelap bergaya tech".
- **Aksen:** vermilion menandai hal yang butuh tangan manusia: tombol aksi utama, penanda bagian aktif, dan job gagal. Di luar itu tetap tinta di atas kertas.

## Palet

Warna inti: kertas hangat dan tinta. Satu aksen: vermilion. Hijau dan okher hanya untuk status fungsional (selesai dan menunggu).

### Terang (default)

| Token | Nilai | Pasangan yang diuji | Rasio | Hasil |
|---|---|---|---|---|
| `--paper` | `#F6F0E4` | latar utama | | |
| `--surface` | `#FCF8F0` | latar input dan blok galat | | |
| `--ink` | `#1C1814` | `--ink` di atas `--paper` | 15.55:1 | AA lulus |
| `--ink` | `#1C1814` | `--ink` di atas `--surface` | 16.66:1 | AA lulus |
| `--ink-muted` | `#5E5549` | `--ink-muted` di atas `--paper` | 6.44:1 | AA lulus |
| `--ink-muted` | `#5E5549` | `--ink-muted` di atas `--surface` | 6.90:1 | AA lulus |
| `--accent` | `#B23A1E` | `--accent` di atas `--paper` | 5.26:1 | AA lulus |
| `--accent-ink` | `#FCF8F0` | `--accent-ink` di atas `--accent` | 5.64:1 | AA lulus |
| `--accent-strong` | `#8F2D15` | `--accent-ink` di atas `--accent-strong` | 7.76:1 | AA lulus |
| `--ok` | `#1F6347` | `--ok` di atas `--paper` | 6.31:1 | AA lulus |
| `--warn` | `#7A5210` | `--warn` di atas `--paper` | 6.08:1 | AA lulus |
| `--rule-strong` | `#8A7D6A` | batas input di atas `--surface` | 3.80:1 | non-teks lulus (3:1) |
| `--rule-strong` | `#8A7D6A` | batas input di atas `--paper` | 3.54:1 | non-teks lulus (3:1) |
| `--ink` vs `--rule-strong` | | isi dan jalur progress bar | 4.39:1 | non-teks lulus (3:1) |
| `--rule` | `#D6CBB8` | garis pemisah dekoratif saja | | |

### Malam (mode gelap)

| Token | Nilai | Pasangan yang diuji | Rasio | Hasil |
|---|---|---|---|---|
| `--paper` | `#16130F` | latar utama | | |
| `--surface` | `#1E1A15` | latar input dan blok galat | | |
| `--ink` | `#F3ECDF` | `--ink` di atas `--paper` | 15.76:1 | AA lulus |
| `--ink` | `#F3ECDF` | `--ink` di atas `--surface` | 14.73:1 | AA lulus |
| `--ink-muted` | `#BDB2A0` | `--ink-muted` di atas `--paper` | 8.85:1 | AA lulus |
| `--ink-muted` | `#BDB2A0` | `--ink-muted` di atas `--surface` | 8.27:1 | AA lulus |
| `--accent` | `#F08562` | `--accent` di atas `--paper` | 7.26:1 | AA lulus |
| `--accent-ink` | `#1A120D` | `--accent-ink` di atas `--accent` | 7.25:1 | AA lulus |
| `--accent-strong` | `#FFA184` | `--accent-ink` di atas `--accent-strong` | 9.40:1 | AA lulus |
| `--ok` | `#7CC9A4` | `--ok` di atas `--paper` | 9.48:1 | AA lulus |
| `--warn` | `#E2B467` | `--warn` di atas `--paper` | 9.66:1 | AA lulus |
| `--rule-strong` | `#7B6F5E` | batas input di atas `--surface` | 3.52:1 | non-teks lulus (3:1) |
| `--ink` vs `--rule-strong` | | isi dan jalur progress bar | 4.18:1 | non-teks lulus (3:1) |
| `--rule` | `#3A332A` | garis pemisah dekoratif saja | | |

Rasio dihitung dengan `contrast-check.py` dari skill antislop-human (rumus luminans relatif WCAG 2.x). Tidak ada teks yang memakai `--rule` sebagai warna huruf.

## Tipografi

- **Judul dan angka utama: Newsreader** (serif variabel, sumbu optical size). Alasan: Newsreader dirancang untuk membaca berita panjang, jadi membawa karakter redaksi ke judul lead dan angka indeks tanpa terasa seperti font dekoratif.
- **Antarmuka dan isi: Public Sans** (sans variabel). Alasan: netral dan kokoh di ukuran kecil untuk label, status, dan pesan galat, serta tidak bersaing dengan serif di judul.
- **Monospace: tumpukan sistem** (`ui-monospace`, Cascadia Mono, SFMono-Regular, Menlo, Consolas). Alasan: hanya untuk pengenal teknis (ID job, tahap worker, nama provider, potongan SQL), bukan sebagai gaya.
- Tidak ada label uppercase dengan letter-spacing lebar. Label memakai huruf normal, ukuran kecil, warna `--ink-muted`.
- Angka yang bisa dibandingkan memakai `tabular-nums`.

## Tata Letak dan Komponen

- **Kepala surat, bukan sidebar.** Navigasi duduk di bawah garis ganda masthead. Setiap tautan menuju halaman nyata: Ringkasan, Sumber, Artikel, Antrean, Gagal, Video, Aktivitas, Pengaturan, Biaya. Di ponsel tautan membungkus ke beberapa baris dengan tinggi sentuh minimal 44px, jadi tidak perlu menu lipat.
- **Lead halaman sebagai focal point.** H1 Ringkasan adalah kalimat status nyata dari data (misalnya "3 job menunggu tindakan."), bukan judul generik. Satu layar, satu hal yang paling menonjol.
- **Blok "Perlu perhatian"** di sebelah lead: daftar angka job gagal, menunggu review, menunggu klip manual, dan dijadwalkan ulang. Diisi dari hitungan nyata, bukan angka contoh.
- **Pita angka** (empat hitungan nyata) memakai garis atas-bawah tinta dan serif besar, bukan empat kartu statistik dengan bayangan.
- **Daftar job dan log** memakai baris dengan garis pemisah, bukan tabel berkotak. Kolom dipilih dari keputusan operator: judul artikel, status, tahap, kemajuan, pemegang lease, galat terakhir.
- **Status** selalu berupa label teks dengan penanda kotak kecil. Warna tidak pernah menjadi satu-satunya pembawa arti: label menyebut statusnya, kotak memperkuat.
- **Radius:** 3px hanya untuk input dan tombol. Tidak ada pil, tidak ada kartu membulat, tidak ada bayangan.
- **Garis dan ruang:** pemisah utama memakai `--ink` atau `--rule`; jarak vertikal bervariasi antar bagian (ritme 2).
- **Tanpa ikon.** Tidak ada pustaka ikon, emoji, atau panah dekoratif. Label teks sudah cukup.

## Gerak

- Hanya transisi warna dan garis bawah 120ms pada hover/focus, aktif hanya untuk pengguna yang tidak memilih `prefers-reduced-motion: reduce`.
- Tidak ada animasi masuk, loading berdenyut, atau loop.
- Progress bar adalah lebar statis dari nilai nyata.

## Tema

- Default terang (kertas). Mode gelap "malam" tersedia lewat tombol teks di baris utilitas ("Mode gelap" / "Mode terang"). Pilihan disimpan di `localStorage` kunci `condend-theme` dan dipasang sebelum paint lewat skrip inline kecil di `<head>`.
- Kedua tema memakai token yang sama dan sudah diuji kontrasnya di tabel atas.

## Aksesibilitas

- `<html lang="id">`, satu `h1` per halaman, heading berurutan, landmark `header`, `nav`, `main`, `footer`.
- Skip link ke `#konten` di awal `<body>`.
- Semua kontrol adalah elemen native (`button`, `a href`, `form action`), punya nama aksesibel, dan tinggi minimal 44px.
- Fokus memakai outline 2px `--accent` dengan offset 2px; tidak ada `outline: none`.
- Input selalu punya `<label>` terlihat; galat diumumkan dengan `role="alert"` dan dihubungkan lewat `aria-describedby`.
- Setiap tampilan data punya keadaan kosong, memuat, dan galat yang menyebut sebab dan langkah berikutnya.
- Gambar dekoratif tidak ada; media berukuran tidak dipakai di Fase 1.

## Alasan Keputusan (satu baris per keputusan)

- **Kertas hangat + tinta:** meniru meja redaksi cetak dan memberi kontras 15:1 tanpa putih steril.
- **Vermilion sebagai satu aksen:** menandai aksi dan kegagalan, satu-satunya hal yang meminta tangan operator.
- **Newsreader untuk judul:** wajah redaksi yang memang dibuat untuk teks berita.
- **Public Sans untuk UI:** netral, jelas di ukuran 13-16px, tidak menyaingi serif.
- **Masthead + garis ganda, tanpa sidebar:** menghindari kerangka dashboard standar dan menghemat lebar untuk isi.
- **H1 berupa kalimat status:** focal point langsung menjawab pertanyaan operator "ada apa hari ini?".
- **Pita angka menggantikan kartu statistik:** angka nyata lebih mudah dibandingkan dalam satu baris tipografis.
- **Tanpa bayangan, tanpa pil:** hierarki dibangun lewat garis, ukuran, dan bobot, bukan dekorasi.
- **Setiap tautan navigasi punya tujuan nyata:** tidak ada tautan ke halaman yang belum dibangun, sehingga navigasi jujur terhadap isi aplikasi.
- **Toggle tema teks tanpa ikon:** tidak menambah pustaka ikon dan langsung menyebut aksinya.
- **Mode terang default, gelap opsional:** meja redaksi terang adalah arah yang dipilih; mode malam melayani operator yang bekerja di malam hari.
