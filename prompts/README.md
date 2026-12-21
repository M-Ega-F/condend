# Prompt Library

Prompt AI Condend disimpan di repositori ini dan diberi versi. Fase 1 (fondasi) baru menyiapkan strukturnya; prompt Gemini untuk analisis artikel, script, dan storyboard ditambahkan pada Fase 3.

## Struktur

```
prompts/
├─ README.md
└─ v1/            # versi prompt aktif pertama, diisi mulai Fase 3
```

## Aturan versi (PRD 6.6)

- Satu folder per versi (`v1/`, `v2/`, dst). Perubahan yang memengaruhi output AI wajib menambah versi baru; berkas versi lama tidak ditimpa.
- Nama berkas mengikuti tahap pipeline, misalnya `analysis.md`, `script.md`, dan `storyboard.md`.
- `app_settings.ai.prompt_version` menyimpan versi aktif (default `v1`). Setiap hasil AI mencatat `prompt_version` dan `model`; `article_analysis` sudah memiliki kedua kolom tersebut, sedangkan `video_scenes` menyimpan prompt visual per scene dan `prompt_pack` untuk mode semi-auto.
- Prompt membaca `language` (default `id`) dan `tone` (default `informatif`) dari `app_settings`, sehingga output tidak terkunci ke satu bahasa atau gaya.
- Prompt analisis dan storyboard wajib mematuhi batasan visual PRD: hanya gambar AI dan motion graphics, tanpa stock footage, gambar editorial, atau video generatif AI.

## Konvensi penulisan prompt (mulai Fase 3)

- Instruksi sistem ditulis dalam bahasa Inggris; bahasa output mengikuti `language` yang diminta.
- Minta JSON ketat sesuai skema yang divalidasi worker. Output tidak valid ditolak dan diregenerasi.
- Sertakan teks artikel dan tanggalnya sebagai satu-satunya sumber fakta. Model dilarang menambah fakta, angka, atau kutipan di luar artikel.
- Prompt gambar menyebut subjek, aksi, latar, komposisi 9:16, dan gaya secara spesifik, tanpa teks di dalam gambar karena subtitle dan grafis ditangani tahap render.
