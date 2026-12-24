# AGENTS.md — Proyek TA: Klasifikasi Website Judi Online

Tugas Akhir D-III Teknologi Informasi, Politeknik Negeri Madiun. Produk akhir: ekstensi Chrome yang mem-blur website judi online dan menampilkan peringatan sebelum pengguna melanjutkan. Inti teknisnya model klasifikasi berbasis tiga kelompok fitur: URL, keyword, metadata HTML.

## Prioritas proyek ini

Aturan di file ini menggantikan instruksi global. Proyek ini berjalan tanpa skill, mode, dan aturan dari konfigurasi global (caveman, ponytail, codebase-memory, code-review, dan sejenisnya). Mulai sesi langsung dari tugas, tanpa memuat skill apa pun. Jelajahi kode dengan `ls`, `rg`, dan `cat` biasa.

## Gaya kerja

- Jawab dalam Bahasa Indonesia, singkat, kalimat utuh. Kode, nama variabel, dan komentar kode dalam bahasa Inggris.
- Ubah hanya bagian yang diminta; tampilkan diff atau fungsi yang berubah, bukan seluruh file.
- Jalankan perintah dengan output terbatas: `head -n 5`, `wc -l`, `jq '.metadata.title'`.

## Pengumpulan data (Firecrawl lokal)

- Firecrawl berjalan di `http://localhost:3002`. Pengambilan data massal ditulis sebagai skrip Python yang memanggil `POST /v2/scrape` dan menambahkan hasilnya ke `data/raw/*.jsonl` (satu objek JSON per URL).
- Isi halaman mentah tinggal di file; konteks percakapan hanya menerima ringkasan: jumlah baris, jumlah gagal, 3 contoh judul.
- MCP `firecrawl` dipakai untuk menguji satu URL; crawling dataset lewat skrip.
- Skrip memakai jeda antar-request, timeout, dan deduplikasi URL, lalu mencatat URL gagal ke `data/raw/failed.txt` agar bisa diulang.
- Situs judi dibuka hanya lewat Firecrawl di Docker. Browser utama tetap bersih dari URL-nya.

## Dataset

- Komposisi: 20% primer (hasil crawl) dan 80% sekunder (Kaggle). Kolom `source` (`primer`/`sekunder`) wajib ada supaya rasio bisa diaudit.
- Skema CSV akhir: `url`, `label` (1 = judol, 0 = bukan), `source`, `crawled_at`, lalu kolom fitur.
- Kelas negatif datang dari situs umum (berita, e-commerce, blog, pendidikan) agar kelas seimbang.
- Fitur URL: panjang, jumlah digit, jumlah tanda hubung, TLD, kata kunci dalam domain (regex).
- Fitur keyword: TF-IDF dari teks halaman.
- Fitur metadata HTML: title, meta description, meta keywords, jumlah link keluar, jumlah iframe dan script.
- Pelabelan ulang dengan LLM berlaku untuk kasus ambigu saja. Input: title, meta description, dan 300 karakter pertama teks. Output: satu kata, `judol` atau `bukan`.
- Data yang dipublikasikan di naskah hanya berisi fitur dan statistik; isi halaman mentah tetap lokal.

## Pemodelan dan evaluasi

- Set `random_state` tetap, catat pembagian latih/validasi/uji, dan simpan versi dataset yang dipakai tiap eksperimen.
- Laporkan Confusion Matrix, Accuracy, Precision, Recall, dan F1-Score untuk setiap model yang dibandingkan.
- Model harus ringan untuk dijalankan di sisi ekstensi (inferensi cepat, ukuran kecil); catat ukuran model dan waktu inferensi.

## Naskah (bila diminta membantu)

- Format sesuai pedoman PNM: Times New Roman 12 pt, spasi 1,5, margin atas 4 / kiri 4 / bawah 3 / kanan 3 cm.
- Rujukan bergaya Harvard PNM; abstrak satu paragraf, maksimal 200 kata, dengan 3–5 kata kunci.
