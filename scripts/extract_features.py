#!/usr/bin/env python3
"""Extract classification features from raw Firecrawl JSONL records.

Reads data/raw/*.jsonl, writes features.csv, texts.csv, skipped.csv and
features_schema.json into the output directory. Every feature must be
recomputable in JavaScript from the URL and the page DOM (ext_ok).
"""
import argparse
import csv
import glob
import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

TWO_LEVEL_TLDS = {"co.id", "or.id", "go.id", "ac.id", "web.id", "my.id", "sch.id"}

FEATURES = [
    # --- url ---
    {"name": "url_len", "type": "int", "group": "url", "desc": "Panjang URL", "ext_ok": True},
    {"name": "host_len", "type": "int", "group": "url", "desc": "Panjang hostname", "ext_ok": True},
    {"name": "path_len", "type": "int", "group": "url", "desc": "Panjang path", "ext_ok": True},
    {"name": "n_digits", "type": "int", "group": "url", "desc": "Jumlah digit di host", "ext_ok": True},
    {"name": "n_hyphens", "type": "int", "group": "url", "desc": "Jumlah tanda hubung di host", "ext_ok": True},
    {"name": "n_dots", "type": "int", "group": "url", "desc": "Jumlah titik di host", "ext_ok": True},
    {"name": "n_subdomains", "type": "int", "group": "url", "desc": "Jumlah subdomain di luar domain utama", "ext_ok": True},
    {"name": "has_query", "type": "bool", "group": "url", "desc": "Ada query string", "ext_ok": True},
    {"name": "is_https", "type": "bool", "group": "url", "desc": "Skema https", "ext_ok": True},
    {"name": "tld", "type": "str", "group": "url", "desc": "TLD, termasuk akhiran dua tingkat (.co.id dst.)", "ext_ok": True},
    {"name": "kw_in_host", "type": "int", "group": "url", "desc": "Jumlah kata leksikon yang muncul di host", "ext_ok": True},
    {"name": "kw_in_path", "type": "int", "group": "url", "desc": "Jumlah kata leksikon yang muncul di path", "ext_ok": True},
    # --- keyword ---
    {"name": "text_len", "type": "int", "group": "keyword", "desc": "Panjang teks tampak (karakter)", "ext_ok": True},
    {"name": "kw_count_body", "type": "int", "group": "keyword", "desc": "Total kemunculan kata leksikon di teks", "ext_ok": True},
    {"name": "kw_unique_body", "type": "int", "group": "keyword", "desc": "Jumlah kata leksikon berbeda yang muncul", "ext_ok": True},
    {"name": "kw_density_body", "type": "float", "group": "keyword", "desc": "kw_count_body / jumlah kata (0 bila teks kosong)", "ext_ok": True},
    # --- metadata ---
    {"name": "title_len", "type": "int", "group": "metadata", "desc": "Panjang title", "ext_ok": True},
    {"name": "kw_in_title", "type": "int", "group": "metadata", "desc": "Kata leksikon di title", "ext_ok": True},
    {"name": "desc_len", "type": "int", "group": "metadata", "desc": "Panjang meta description", "ext_ok": True},
    {"name": "kw_in_desc", "type": "int", "group": "metadata", "desc": "Kata leksikon di meta description", "ext_ok": True},
    {"name": "meta_keywords_n", "type": "int", "group": "metadata", "desc": "Jumlah item di meta keywords (dipisah koma)", "ext_ok": True},
    {"name": "kw_in_meta_keywords", "type": "int", "group": "metadata", "desc": "Kata leksikon di meta keywords", "ext_ok": True},
    {"name": "n_links", "type": "int", "group": "metadata", "desc": "Jumlah elemen <a href>", "ext_ok": True},
    {"name": "n_links_external", "type": "int", "group": "metadata", "desc": "Jumlah link dengan host berbeda dari halaman", "ext_ok": True},
    {"name": "ratio_links_external", "type": "float", "group": "metadata", "desc": "n_links_external / n_links (0 bila tanpa link)", "ext_ok": True},
    {"name": "n_iframe", "type": "int", "group": "metadata", "desc": "Jumlah <iframe>", "ext_ok": True},
    {"name": "n_script", "type": "int", "group": "metadata", "desc": "Jumlah <script>", "ext_ok": True},
    {"name": "n_img", "type": "int", "group": "metadata", "desc": "Jumlah <img>", "ext_ok": True},
    {"name": "n_forms", "type": "int", "group": "metadata", "desc": "Jumlah <form>", "ext_ok": True},
    {"name": "has_password_input", "type": "bool", "group": "metadata", "desc": "Ada <input type=password>", "ext_ok": True},
    {"name": "has_og_title", "type": "bool", "group": "metadata", "desc": "Ada tag og:title", "ext_ok": True},
    {"name": "html_len", "type": "int", "group": "metadata", "desc": "Panjang HTML mentah", "ext_ok": True},
]


def load_lexicon(path: str) -> list[str]:
    """Read one lowercase keyword per line, dropping blanks and duplicates."""
    with open(path, encoding="utf-8") as f:
        words = [line.strip().lower() for line in f if line.strip()]
    return sorted(set(words))


def read_records(patterns: list[str]) -> list[dict[str, Any]]:
    """Read all JSONL files matching the glob patterns, sorted by url."""
    records = []
    for pattern in patterns:
        for path in sorted(glob.glob(pattern)):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        records.append({"url": f"<bad-json:{path}>", "__bad_json": True})
    records.sort(key=lambda r: r.get("url", ""))
    return records


def _tld(host: str) -> str:
    labels = host.split(".")
    if len(labels) >= 3 and ".".join(labels[-2:]) in TWO_LEVEL_TLDS:
        return ".".join(labels[-2:])
    return labels[-1] if labels else ""


def url_features(url: str, lexicon: list[str]) -> dict[str, Any]:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path or "/"
    labels = host.split(".") if host else []
    base_labels = 3 if ".".join(labels[-2:]) in TWO_LEVEL_TLDS else 2
    return {
        "url_len": len(url),
        "host_len": len(host),
        "path_len": len(path),
        "n_digits": sum(c.isdigit() for c in host),
        "n_hyphens": host.count("-"),
        "n_dots": host.count("."),
        "n_subdomains": max(0, len(labels) - base_labels),
        "has_query": bool(parsed.query),
        "is_https": parsed.scheme == "https",
        "tld": _tld(host),
        # domain biasanya tanpa pemisah, jadi cocokkan sebagai substring
        "kw_in_host": sum(1 for k in lexicon if k in host),
        "kw_in_path": sum(1 for k in lexicon if k in path.lower()),
    }


def visible_text(soup: BeautifulSoup) -> str:
    """Title + meta description + meta keywords + visible text, lowercase."""
    parts: list[str] = []
    if soup.title:
        parts.append(soup.title.get_text(" ", strip=True))
    parts.append(_meta_content(soup, "description"))
    parts.append(_meta_content(soup, "keywords"))
    body = soup
    for tag in body(["script", "style"]):
        tag.decompose()
    parts.append(body.get_text(" ", strip=True))
    return re.sub(r"\s+", " ", " ".join(parts)).strip().lower()


def _meta_content(soup: BeautifulSoup, name: str) -> str:
    tag = soup.find("meta", attrs={"name": name})
    return (tag.get("content") or "") if tag else ""


def _kw_matches(text: str, lexicon: list[str]) -> tuple[int, int]:
    total = 0
    unique = 0
    for word in lexicon:
        n = len(re.findall(rf"\b{re.escape(word)}\b", text))
        total += n
        if n:
            unique += 1
    return total, unique


def html_features(soup: BeautifulSoup, html: str, text: str,
                  lexicon: list[str], page_host: str) -> dict[str, Any]:
    title = soup.title.get_text(strip=True) if soup.title else ""
    desc = _meta_content(soup, "description")
    meta_kw_items = [s.strip() for s in _meta_content(soup, "keywords").split(",") if s.strip()]
    links = soup.find_all("a", href=True)
    external = 0
    for a in links:
        host = (urlparse(a["href"]).hostname or "").lower()
        if host and host != page_host:
            external += 1
    kw_title = sum(1 for k in lexicon if re.search(rf"\b{re.escape(k)}\b", title.lower()))
    kw_desc = sum(1 for k in lexicon if re.search(rf"\b{re.escape(k)}\b", desc.lower()))
    kw_meta = sum(1 for k in lexicon if re.search(rf"\b{re.escape(k)}\b", " ".join(meta_kw_items).lower()))
    has_password = soup.find("input", attrs={"type": "password"}) is not None
    has_og = (soup.find("meta", attrs={"property": "og:title"})
              or soup.find("meta", attrs={"name": "og:title"})) is not None
    return {
        "title_len": len(title),
        "kw_in_title": kw_title,
        "desc_len": len(desc),
        "kw_in_desc": kw_desc,
        "meta_keywords_n": len(meta_kw_items),
        "kw_in_meta_keywords": kw_meta,
        "n_links": len(links),
        "n_links_external": external,
        "ratio_links_external": external / len(links) if links else 0.0,
        "n_iframe": len(soup.find_all("iframe")),
        "n_script": len(soup.find_all("script")),
        "n_img": len(soup.find_all("img")),
        "n_forms": len(soup.find_all("form")),
        "has_password_input": has_password,
        "has_og_title": has_og,
        "html_len": len(html),
    }


def build_row(record: dict[str, Any], lexicon: list[str],
              max_text_chars: int) -> tuple[dict[str, Any] | None, str | None, str]:
    """Return (features, text, skip_reason); exactly one of the first two is set."""
    url = record.get("url", "")
    if record.get("__bad_json"):
        return None, None, "bad_json"
    if record.get("http_status") != 200:
        return None, None, f"http_status_{record.get('http_status')}"
    html = record.get("raw_html") or ""
    if not html.strip():
        return None, None, "empty_raw_html"
    try:
        soup = BeautifulSoup(html, "html.parser")
        text = visible_text(soup)[:max_text_chars]
    except Exception as exc:  # parsing gagal
        return None, None, f"parse_error:{type(exc).__name__}"
    final_url = record.get("final_url") or url
    page_host = (urlparse(final_url).hostname or "").lower()
    feats = url_features(final_url, lexicon)
    feats.update(html_features(soup, html, text, lexicon, page_host))
    kw_count, kw_unique = _kw_matches(text, lexicon)
    words = text.split()
    feats.update({
        "text_len": len(text),
        "kw_count_body": kw_count,
        "kw_unique_body": kw_unique,
        "kw_density_body": kw_count / len(words) if words else 0.0,
    })
    return feats, text, None


def _fmt(value: Any, ftype: str) -> Any:
    if ftype == "bool":
        return int(bool(value))
    if ftype == "float":
        return round(float(value), 6)
    if ftype == "int":
        return int(value)
    return value  # str


def write_outputs(rows: list[dict[str, Any]], texts: list[dict[str, Any]],
                  skipped: list[dict[str, str]], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    names = [f["name"] for f in FEATURES]
    types = {f["name"]: f["type"] for f in FEATURES}
    with open(out_dir / "features.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["url", "label", "source"] + names)
        for row in rows:
            w.writerow([row["url"], row["label"], row["source"]]
                       + [_fmt(row[n], types[n]) for n in names])
    with open(out_dir / "texts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["url", "label", "source", "text"])
        for row in texts:
            w.writerow([row["url"], row["label"], row["source"], row["text"]])
    with open(out_dir / "skipped.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["url", "reason"])
        w.writerows([(s["url"], s["reason"]) for s in skipped])
    with open(out_dir / "features_schema.json", "w", encoding="utf-8") as f:
        json.dump(FEATURES, f, indent=2, ensure_ascii=False)
        f.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ekstraksi fitur dataset judol.")
    parser.add_argument("--input", nargs="+", default=["data/raw/*.jsonl"],
                        help="Pola glob satu atau lebih file JSONL")
    parser.add_argument("--out-dir", default="data/processed")
    parser.add_argument("--lexicon", default="config/keywords_judol.txt")
    parser.add_argument("--max-text-chars", type=int, default=5000)
    args = parser.parse_args(argv)

    lexicon = load_lexicon(args.lexicon)
    records = read_records(args.input)
    rows, texts, skipped = [], [], []
    for record in records:
        feats, text, reason = build_row(record, lexicon, args.max_text_chars)
        if reason:
            skipped.append({"url": record.get("url", ""), "reason": reason})
            continue
        rows.append({"url": record.get("url", ""), "label": record.get("label", 0),
                     "source": record.get("source", ""), **feats})
        texts.append({"url": record.get("url", ""), "label": record.get("label", 0),
                      "source": record.get("source", ""), "text": text or ""})
    write_outputs(rows, texts, skipped, Path(args.out_dir))

    # ringkasan
    print(f"Dibaca   : {len(records)}")
    print(f"Diproses : {len(rows)}")
    print(f"Dilewati : {len(skipped)}")
    for key in ("label", "source"):
        counts: dict[Any, int] = {}
        for row in rows:
            counts[row[key]] = counts.get(row[key], 0) + 1
        print(f"Per {key:<6}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items(), key=str)))
    types = {f["name"]: f["type"] for f in FEATURES}
    numeric = [f["name"] for f in FEATURES if types[f["name"]] in ("int", "float", "bool")]
    means = {n: (sum(r[n] for r in rows) / len(rows) if rows else 0.0) for n in numeric}
    top = sorted(means.items(), key=lambda kv: kv[1], reverse=True)[:5]
    print("5 fitur rata-rata tertinggi:")
    for name, mean in top:
        print(f"  {name} = {mean:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
