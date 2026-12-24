#!/usr/bin/env python3
"""Scrape raw pages via a local Firecrawl instance into JSONL.

Example:
    python scripts/scrape_firecrawl.py --input data/urls_judol.txt --label 1 --out data/raw/judol.jsonl
"""
import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

FIRECRAWL_URL = os.environ.get("FIRECRAWL_URL", "http://localhost:3002")
MAX_HTML_BYTES = 500 * 1024
WRITE_LOCK = threading.Lock()


def check_health(base_url: str, timeout: int = 10) -> bool:
    """Return True when the local Firecrawl instance is ready."""
    try:
        r = requests.get(f"{base_url}/v0/health/readiness", timeout=timeout)
        return r.status_code == 200
    except requests.RequestException:
        return False


def load_urls(path: str) -> list[str]:
    """Read one URL per line; skip blank lines and lines starting with '#'."""
    urls = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            urls.append(line)
    return urls


def normalize_url(raw: str) -> str:
    """Add https:// when the scheme is missing, strip spaces and trailing slash."""
    url = raw.strip()
    if "://" not in url:
        url = "https://" + url
    p = urlparse(url)
    path = p.path.rstrip("/")
    suffix = f"?{p.query}" if p.query else ""
    return f"{p.scheme}://{p.netloc.lower()}{path}{suffix}"


def dedupe(urls: list[str]) -> list[str]:
    """Drop duplicates by lowercased host without trailing slash, keep first order."""
    seen: set[str] = set()
    out = []
    for u in urls:
        n = normalize_url(u)
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def load_done(out_path: str) -> set[str]:
    """URLs already present in the output JSONL (resume support)."""
    done: set[str] = set()
    p = Path(out_path)
    if not p.exists():
        return done
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            done.add(json.loads(line)["url"])
        except (json.JSONDecodeError, KeyError):
            continue
    return done


def scrape_one(url: str, timeout: int, retries: int) -> tuple[dict | None, str]:
    """Scrape one URL; return (record, "") on success or (None, reason)."""
    body = {
        "url": url,
        "formats": ["rawHtml", "links"],
        "onlyMainContent": False,
        "timeout": timeout * 1000,
    }
    backoffs = [2.0, 4.0]
    attempts = retries + 1
    for attempt in range(attempts):
        if attempt > 0:
            time.sleep(backoffs[min(attempt - 1, len(backoffs) - 1)])
        try:
            r = requests.post(f"{FIRECRAWL_URL}/v2/scrape", json=body, timeout=timeout + 10)
        except requests.RequestException as e:
            reason = type(e).__name__
            if attempt == attempts - 1:
                return None, reason
            continue
        if r.status_code >= 500:
            reason = f"http {r.status_code}"
            if attempt == attempts - 1:
                return None, reason
            continue
        if r.status_code != 200:
            return None, f"http {r.status_code}"
        try:
            resp = r.json()
        except ValueError:
            return None, "invalid json"
        if not resp.get("success"):
            msg = str(resp.get("error") or "scrape failed")
            return None, msg.split("\n")[0][:80]
        data = resp.get("data") or {}
        meta = data.get("metadata") or {}
        # Firecrawl reports success even for 4xx pages (e.g. NXDOMAIN parks);
        # a non-2xx page is useless as a dataset sample.
        if meta.get("statusCode") and meta["statusCode"] >= 400:
            return None, f"http {meta['statusCode']}"
        final_url = meta.get("sourceURL") or meta.get("url") or url
        record = {
            "url": url,
            "final_url": final_url,
            "label": None,  # filled by caller
            "source": "primer",
            "crawled_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "http_status": meta.get("statusCode"),
            "metadata": meta,
            "links": data.get("links") or [],
            "raw_html": (data.get("rawHtml") or "").encode("utf-8")[:MAX_HTML_BYTES].decode("utf-8", "ignore"),
        }
        return record, ""
    return None, "unreachable"  # pragma: no cover


def write_record(out_path: str, record: dict) -> None:
    """Append one JSONL line under a lock and flush it immediately."""
    with WRITE_LOCK:
        with open(out_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()


def print_progress(done: int, total: int, ok: int, failed: int) -> None:
    if done % 25 == 0:
        print(f"selesai {done}/{total}, berhasil {ok}, gagal {failed}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Scrape URLs via local Firecrawl into JSONL.")
    ap.add_argument("--input", required=True)
    ap.add_argument("--label", required=True, type=int, choices=[0, 1])
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--limit", type=int, default=0, help="process only the first N URLs")
    ap.add_argument("--retry-failed", action="store_true", help="retry URLs from the failed file")
    args = ap.parse_args()

    if not check_health(FIRECRAWL_URL):
        print(f"Firecrawl belum berjalan, jalankan `docker compose up -d` di ~/firecrawl ({FIRECRAWL_URL})", file=sys.stderr)
        return 1

    failed_path = args.out + ".failed.txt"
    urls = dedupe(load_urls(args.input))
    if args.retry_failed and Path(failed_path).exists():
        old_failed = [line.split("\t", 1)[0] for line in Path(failed_path).read_text(encoding="utf-8").splitlines() if line.strip()]
        urls = dedupe(urls + old_failed)
        # Old failed URLs are retried below; start a fresh failed file.
        Path(failed_path).unlink(missing_ok=True)
    if args.limit > 0:
        urls = urls[: args.limit]
    if not urls:
        print("tidak ada URL untuk diproses")
        return 0

    done_set = load_done(args.out)
    todo = [u for u in urls if u not in done_set]
    skipped = len(urls) - len(todo)
    total = len(todo)
    print(f"total input {len(urls)}, dilewati (sudah ada) {skipped}, diproses {total}")

    counters = {"done": 0, "ok": 0, "failed": 0}
    next_i = [0]
    stop = threading.Event()
    start = time.monotonic()

    def worker() -> None:
        # Pull the next URL under a lock, then pace this worker with --delay.
        while not stop.is_set():
            with WRITE_LOCK:
                if next_i[0] >= total:
                    return
                url = todo[next_i[0]]
                next_i[0] += 1
            t0 = time.monotonic()
            record, reason = scrape_one(url, args.timeout, args.retries)
            if record:
                record["label"] = args.label
                write_record(args.out, record)
            else:
                with WRITE_LOCK:
                    with open(failed_path, "a", encoding="utf-8") as f:
                        f.write(f"{url}\t{reason}\n")
                        f.flush()
            with WRITE_LOCK:
                counters["done"] += 1
                counters["ok" if record else "failed"] += 1
                done, ok, failed = counters["done"], counters["ok"], counters["failed"]
            print_progress(done, total, ok, failed)
            elapsed = time.monotonic() - t0
            if elapsed < args.delay:
                time.sleep(args.delay - elapsed)

    interrupted = False
    try:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            for _ in range(args.workers):
                ex.submit(worker)
    except KeyboardInterrupt:
        interrupted = True
        stop.set()
        print("\n[dihentikan] Ctrl+C", flush=True)

    elapsed = time.monotonic() - start
    avg = elapsed / counters["done"] if counters["done"] else 0.0
    out_size = Path(args.out).stat().st_size if Path(args.out).exists() else 0
    status = "sebagian (dihentikan)" if interrupted else "selesai"
    print(
        f"ringkasan ({status}): total input {len(urls)}, dilewati {skipped}, "
        f"berhasil {counters['ok']}, gagal {counters['failed']}, "
        f"rata-rata {avg:.2f} s/URL, ukuran {args.out} {out_size} bytes"
    )
    if interrupted:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
