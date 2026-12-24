# TASK: Skrip ekstraksi fitur dataset TA

## Prompt singkat (tempel ke OpenCode)

> Baca `TASK-extract-features.md`, lalu buat `scripts/extract_features.py` dan `config/keywords_judol.txt` sesuai spesifikasinya. Setelah selesai, jalankan pada `data/raw/test.jsonl` (buat 3 baris contoh sendiri bila belum ada) dan tampilkan ringkasan hasilnya. Dependensi: `beautifulsoup4` dan pustaka standar.

## Tujuan

Mengubah `data/raw/*.jsonl` (keluaran `scrape_firecrawl.py`) menjadi tabel fitur siap pakai untuk pelatihan model klasifikasi judol: satu baris per URL, satu kolom per fitur, ditambah label.

## Prinsip desain

- **Dihitung ulang di ekstensi.** Setiap fitur harus bisa dihitung di JavaScript dari URL dan DOM halaman yang sedang dibuka. Kolom `ext_ok` di skema (lihat bawah) menandai fitur yang memenuhi syarat ini.
- **Deterministik.** Input yang sama menghasilkan file yang identik (urutan baris diurutkan berdasarkan `url`, urutan kolom tetap).
- **Tanpa leakage.** Skrip ini tidak melatih TF-IDF atau transformasi apa pun yang belajar dari data. Pembobotan TF-IDF dilatih di skrip pelatihan setelah pembagian latih/uji; skrip ini hanya menyediakan teks bersih dan hitungan berbasis leksikon tetap.

## Antarmuka

```
python scripts/extract_features.py \
  --input "data/raw/*.jsonl" \
  --out-dir data/processed \
  --lexicon config/keywords_judol.txt
```

| Argumen | Default | Keterangan |
|---|---|---|
| `--input` | `data/raw/*.jsonl` | Pola glob satu atau lebih file JSONL |
| `--out-dir` | `data/processed` | Folder keluaran (dibuat bila belum ada) |
| `--lexicon` | `config/keywords_judol.txt` | Daftar kata kunci, satu per baris, huruf kecil |
| `--max-text-chars` | `5000` | Batas panjang kolom teks |

## Format masukan

Baris JSON dengan kunci: `url`, `final_url`, `label`, `source`, `crawled_at`, `http_status`, `metadata`, `links`, `raw_html`.

## Berkas keluaran (di `--out-dir`)

1. **`features.csv`**: kolom `url`, `label`, `source`, lalu seluruh fitur numerik/kategorikal di tabel fitur.
2. **`texts.csv`**: kolom `url`, `label`, `source`, `text`. Isi `text` = title + meta description + meta keywords + teks tampak halaman (tanpa `<script>` dan `<style>`), huruf kecil, spasi dirapikan, dipotong sesuai `--max-text-chars`.
3. **`skipped.csv`**: kolom `url`, `reason`. Baris dilewati bila `http_status` bukan 200, `raw_html` kosong, atau parsing gagal.
4. **`features_schema.json`**: daftar kolom fitur dengan `name`, `type` (`int`, `float`, `bool`, `str`), `group` (`url`/`keyword`/`metadata`), `desc`, dan `ext_ok` (true/false).

Nilai hilang: fitur numerik = `0`, teks = `""`. Berkas tidak mengandung `NaN`.

## Tabel fitur

URL dihitung dari `final_url` (jika kosong, dari `url`).

**Kelompok `url`**

| Fitur | Keterangan |
|---|---|
| `url_len` | Panjang URL |
| `host_len` | Panjang hostname |
| `path_len` | Panjang path |
| `n_digits` | Jumlah digit di host |
| `n_hyphens` | Jumlah tanda hubung di host |
| `n_dots` | Jumlah titik di host |
| `n_subdomains` | Jumlah subdomain di luar domain utama |
| `has_query` | Ada query string (bool) |
| `is_https` | Skema https (bool) |
| `tld` | TLD sebagai string; tangani akhiran dua tingkat `co.id`, `or.id`, `go.id`, `ac.id`, `web.id`, `my.id`, `sch.id` |
| `kw_in_host` | Jumlah kata leksikon yang muncul di host |
| `kw_in_path` | Jumlah kata leksikon yang muncul di path |

**Kelompok `keyword`**

| Fitur | Keterangan |
|---|---|
| `text_len` | Panjang teks tampak (karakter) |
| `kw_count_body` | Total kemunculan kata leksikon di teks |
| `kw_unique_body` | Jumlah kata leksikon berbeda yang muncul |
| `kw_density_body` | `kw_count_body / jumlah kata` (0 bila teks kosong) |

**Kelompok `metadata`**

| Fitur | Keterangan |
|---|---|
| `title_len` | Panjang title |
| `kw_in_title` | Kata leksikon di title |
| `desc_len` | Panjang meta description |
| `kw_in_desc` | Kata leksikon di meta description |
| `meta_keywords_n` | Jumlah item di meta keywords (dipisah koma) |
| `kw_in_meta_keywords` | Kata leksikon di meta keywords |
| `n_links` | Jumlah elemen `<a href>` |
| `n_links_external` | Jumlah link yang host-nya berbeda dari halaman |
| `ratio_links_external` | `n_links_external / n_links` (0 bila tanpa link) |
| `n_iframe` | Jumlah `<iframe>` |
| `n_script` | Jumlah `<script>` |
| `n_img` | Jumlah `<img>` |
| `n_forms` | Jumlah `<form>` |
| `has_password_input` | Ada `<input type="password">` (bool) |
| `has_og_title` | Ada tag `og:title` (bool) |
| `html_len` | Panjang HTML mentah |

Fitur dari `links` hasil Firecrawl tidak dipakai; semua dihitung dari `raw_html` supaya setara dengan DOM yang dilihat ekstensi.

## Leksikon awal (`config/keywords_judol.txt`)

Buat file dengan isi awal berikut, satu kata per baris, lalu tambah sesuai pengamatan datamu:

```
slot
gacor
maxwin
togel
judi
casino
poker
bet
jackpot
scatter
rtp
sbobet
sportsbook
deposit
bonus
pragmatic
zeus
olympus
```

Pencocokan memakai batas kata (regex `\b`) dan huruf kecil. Kata di dalam URL dicocokkan sebagai substring karena domain biasanya tanpa pemisah.

## Struktur kode

Fungsi kecil dan terpisah: `load_lexicon`, `read_records`, `url_features`, `html_features`, `visible_text`, `build_row`, `write_outputs`, `main`. Type hints pada fungsi publik. Parser: `BeautifulSoup(html, "html.parser")`. TLD dan hostname ditangani dengan `urllib.parse` dan logika sendiri, tanpa library tambahan. Tulis `features_schema.json` dari satu definisi `FEATURES` supaya skema dan CSV selalu sinkron.

## Kriteria selesai

Semua poin terpenuhi dan terlihat di output uji:

- Uji pada `data/raw/test.jsonl` (3 baris: dua judol-like, satu situs umum) menghasilkan 3 baris di `features.csv` dan `texts.csv` dengan jumlah kolom sama dengan isi `features_schema.json` ditambah 3 kolom identitas.
- Tidak ada nilai `NaN` atau sel kosong di kolom numerik (`grep -c nan features.csv` memberi 0).
- Menjalankan ulang perintah yang sama menghasilkan `features.csv` dengan checksum identik (`sha256sum`).
- Baris dengan `http_status` 404 atau `raw_html` kosong masuk ke `skipped.csv` beserta alasannya.
- Ringkasan akhir tercetak: total dibaca, diproses, dilewati, jumlah per `label`, jumlah per `source`, dan 5 kolom fitur dengan nilai rata-rata tertinggi.

## Aturan kerja agent

- Isi HTML dan teks halaman tetap di file; ke percakapan hanya ringkasan hasil dan `head -n 3` dari CSV.
- Perubahan daftar fitur dilakukan di satu tempat (`FEATURES`), lalu `features_schema.json` dibangkitkan otomatis.
- Saat menambah fitur baru, tandai `ext_ok` dan pastikan bisa ditulis ulang di JavaScript.
