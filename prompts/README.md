# Prompt Library

Prompt AI Condend disimpan di repository dan diberi versi. Sejak Fase 3, berkas prompt aktif berada di dalam paket worker:

```
worker/src/condend_worker/ai/prompts/
├─ v1/
│  ├─ analysis.md      # FR-06/FR-07 analisis + eligibility
│  ├─ script.md        # FR-08 script video
│  └─ storyboard.md    # FR-09 storyboard per scene
```

Alasan lokasinya di dalam paket worker: image Docker worker dibangun dari direktori `worker/`, jadi berkas di luar folder itu tidak ikut ke image Northflank. Dengan menyimpannya di paket, prompt ikut terversi bersama kode dan tersedia saat runtime.

## Aturan versi (PRD 6.6)

- Satu folder per versi (`v1/`, `v2/`, dst). Perubahan yang memengaruhi output AI wajib menambah versi baru; berkas versi lama tidak ditimpa.
- Nama berkas mengikuti tahap pipeline: `analysis.md`, `script.md`, dan `storyboard.md`.
- `app_settings.ai.prompt_version` menyimpan versi aktif (default `v1`). Setiap hasil AI mencatat `prompt_version` dan `model`; `article_analysis` dan `video_scripts` memiliki kolom tersebut.
- Prompt membaca `language` (default `id`) dan `tone` (default `informatif`) dari `app_settings`, sehingga output tidak terkunci ke satu bahasa atau gaya.
- Prompt analisis dan storyboard wajib mematuhi batasan visual PRD: hanya gambar AI dan motion graphics, tanpa stock footage, gambar editorial, atau video generatif AI.

## Konvensi penulisan prompt

- Instruksi sistem ditulis dalam bahasa Inggris; bahasa output mengikuti `language` yang diminta.
- Minta JSON ketat sesuai skema yang divalidasi worker. Output tidak valid ditolak dan diregenerasi satu kali.
- Sertakan teks artikel dan tanggalnya sebagai satu-satunya sumber fakta. Model dilarang menambah fakta, angka, atau kutipan di luar artikel.
- Prompt gambar menyebut subjek, aksi, latar, komposisi 9:16, dan gaya secara spesifik, tanpa teks di dalam gambar karena subtitle dan grafis ditangani tahap render.
