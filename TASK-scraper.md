# TASK: Skrip Python scraping dataset TA dengan Firecrawl lokal

## Prompt singkat (tempel ke OpenCode)

> Baca `TASK-scraper.md`, lalu buat `scripts/scrape_firecrawl.py` sesuai spesifikasinya. Setelah selesai, jalankan uji pada 3 URL dari `data/urls_test.txt` dan tampilkan ringkasan hasilnya. Tulis skrip dalam satu file, tanpa dependensi selain `requests`.

## Tujuan

Mengumpulkan data primer untuk klasifikasi website judi online: mengunduh HTML mentah, metadata, dan daftar link tiap URL lewat Firecrawl lokal, lalu menyimpannya ke JSONL untuk diekstrak fiturnya pada tahap berikutnya.

## Antarmuka

```
python scripts/scrape_firecrawl.py --input data/urls_judol.txt --label 1 --out data/raw/judol.jsonl
python scripts/scrape_firecrawl.py --input data/urls_negatif.txt --label 0 --out data/raw/negatif.jsonl
```

Argumen:

| Argumen | Default | Keterangan |
|---|---|---|
| `--input` | wajib | File teks, satu URL per baris; baris kosong dan baris berawalan `#` dilewati |
| `--label` | wajib | `1` = judol, `0` = bukan |
| `--out` | wajib | File JSONL keluaran (mode append) |
| `--workers` | `3` | Jumlah request paralel |
| `--delay` | `1.0` | Jeda detik antar-request per worker |
| `--timeout` | `60` | Batas waktu per URL, detik |
| `--retries` | `2` | Percobaan ulang untuk error jaringan dan status 5xx |
| `--limit` | tanpa batas | Proses hanya N URL pertama (untuk uji) |
| `--retry-failed` | mati | Proses ulang URL yang tercatat di file gagal |

Alamat Firecrawl dibaca dari env `FIRECRAWL_URL` (default `http://localhost:3002`). Instance lokal tidak butuh API key.

## Pemanggilan Firecrawl

`POST {FIRECRAWL_URL}/v2/scrape` dengan body:

```json
{
  "url": "<url>",
  "formats": ["rawHtml", "links"],
  "onlyMainContent": false,
  "timeout": 60000
}
```

Data berada di `response["data"]`: `rawHtml`, `links`, dan `metadata` (title, description, keywords, og tags, `statusCode`, dst.). `timeout` dalam milidetik.

## Format keluaran (satu baris JSON per URL)

```json
{
  "url": "https://contoh.com",
  "final_url": "https://contoh.com/home",
  "label": 1,
  "source": "primer",
  "crawled_at": "2026-12-05T10:00:00+00:00",
  "http_status": 200,
  "metadata": {},
  "links": [],
  "raw_html": "..."
}
```

- `final_url` diambil dari `metadata.sourceURL` atau `metadata.url` bila ada, selain itu sama dengan `url`.
- `raw_html` dipotong maksimal 500 KB per halaman.
- `ensure_ascii=False`, encoding UTF-8.

## Perilaku

1. **Cek kesiapan.** Sebelum mulai, panggil `GET {FIRECRAWL_URL}/v0/health/readiness`. Jika gagal, cetak pesan "Firecrawl belum berjalan, jalankan `docker compose up -d` di ~/firecrawl" lalu keluar dengan kode 1.
2. **Normalisasi dan deduplikasi.** Tambahkan `https://` bila skema tidak ada, hapus spasi, buang URL kembar (huruf kecil pada host, tanpa trailing slash).
3. **Resume.** Muat URL yang sudah ada di `--out` dan lewati. Menjalankan ulang perintah yang sama menghasilkan 0 URL baru.
4. **Kegagalan.** Setiap URL gagal setelah semua percobaan ditulis ke file di samping `--out` dengan akhiran `.failed.txt`, format `url<TAB>alasan singkat`. Dengan `--retry-failed`, skrip memproses isi file itu dan menghapus baris yang berhasil.
5. **Backoff.** Jeda antar-percobaan ulang: 2 detik, lalu 4 detik.
6. **Penulisan aman.** Tulis ke `--out` dengan lock (satu penulis pada satu waktu) dan `flush()` setelah tiap baris, supaya data tidak hilang bila proses dihentikan.
7. **Progres.** Cetak satu baris tiap 25 URL: `selesai/total, berhasil, gagal`.
8. **Ringkasan akhir.** Cetak: total input, dilewati (sudah ada), berhasil, gagal, rata-rata waktu per URL, dan ukuran file keluaran.
9. **Ctrl+C.** Hentikan worker dengan rapi, tulis ringkasan sementara, lalu keluar.

## Struktur kode

Fungsi kecil dan terpisah: `check_health`, `load_urls`, `load_done`, `scrape_one`, `write_record`, `main`. Type hints pada fungsi publik. Tanpa kelas, tanpa dependensi selain `requests` dan pustaka standar. Komentar secukupnya dalam bahasa Inggris.

## Kriteria selesai

Semua poin berikut terpenuhi dan terlihat di output uji:

- Uji pada 3 URL (`data/urls_test.txt`, isi dengan situs umum seperti `example.com`) menghasilkan 3 baris valid di JSONL (`jq -c '{url,http_status,title:.metadata.title}'` menampilkan ketiganya).
- Menjalankan ulang perintah yang sama melaporkan 0 URL baru diproses.
- URL tidak valid (misal `https://domain-tidak-ada-12345.test`) masuk ke `.failed.txt` tanpa menghentikan proses.
- Skrip menolak jalan dengan pesan jelas bila Firecrawl mati.

## Aturan kerja agent

- Isi halaman tetap di file; ke percakapan hanya ringkasan hasil dan 3 contoh judul.
- URL situs judi dibuka hanya lewat Firecrawl di Docker.
- Skrip tidak mengeksekusi JavaScript atau mengunduh berkas dari situs target selain respons Firecrawl.
- Ekstraksi fitur (TF-IDF, fitur URL, metadata) menjadi tugas terpisah di `scripts/extract_features.py`; skrip scraping hanya mengumpulkan data mentah.
