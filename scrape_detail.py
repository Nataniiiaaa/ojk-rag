"""
Tahap 3: Buka halaman detail + download PDF, HANYA untuk regulasi dipakai = 1.

Setup (sekali):
    pip install requests beautifulsoup4

Jalankan:
    python scrape_detail.py            # yang belum pernah di-scrape detailnya
    python scrape_detail.py --ulang    # scrape ulang semua yang dipakai = 1

Output:
    data/raw/utama/*.pdf     -> teks lengkap regulasi (dipakai untuk RAG)
    data/raw/abstrak/*.pdf
    data/raw/faq/*.pdf       -> bahan pertanyaan evaluasi
    + kolom subsektor, tanggal_berlaku, abstrak, catatan, pdf_path, pdf_hash di DB
"""
import argparse
import hashlib
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, unquote

import requests
from bs4 import BeautifulSoup

import db

RAW_DIR = Path("data/raw")
HEADERS = {"User-Agent": "Mozilla/5.0 (student research project)"}
DELAY = 2  # detik antar request, biar sopan ke server OJK


def get(url, retries=3):
    for i in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=60)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            print(f"   [retry {i + 1}] {e}")
            time.sleep(3)
    raise RuntimeError(f"Gagal mengambil {url}")


def field_after(lines, label):
    """Cari baris berisi label (mis. 'SubSektor'), ambil nilai sesudahnya.
    Menangani 2 format: 'SubSektor : Efek' (1 baris) atau label & nilai beda baris."""
    for i, line in enumerate(lines):
        m = re.match(rf"^{label}\s*:?\s*(.*)$", line, re.IGNORECASE)
        if m:
            value = m.group(1).strip(" :")
            if value:
                return value
            if i + 1 < len(lines):
                return lines[i + 1].strip(" :")
    return None


def section(text, start, ends):
    """Ambil teks dari judul bagian `start` sampai salah satu judul di `ends`."""
    m = re.search(rf"\n{start}\s*\n(.*?)(?=\n(?:{'|'.join(ends)})\s*\n|\Z)", text, re.S)
    return m.group(1).strip() if m else None


def parse_tanggal(s):
    """Web OJK pakai format US: 9/21/2027 -> 2027-09-21."""
    if not s:
        return None
    try:
        return datetime.strptime(s.split()[0], "%m/%d/%Y").date().isoformat()
    except ValueError:
        return s  # simpan apa adanya kalau format beda


def classify(filename):
    name = filename.lower()
    if name.startswith("abstrak"):
        return "abstrak"
    if name.startswith("faq"):
        return "faq"
    return "utama"


def md5(path):
    return hashlib.md5(path.read_bytes()).hexdigest()


def download_pdf(url, out):
    """Download kalau belum ada. Return path, atau None kalau bukan PDF."""
    if out.exists():
        return out
    r = get(url)
    if not r.content.startswith(b"%PDF"):
        print(f"   [skip] bukan PDF: {url}")
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(r.content)
    time.sleep(DELAY)
    return out


def scrape_one(row):
    soup = BeautifulSoup(get(row["url_detail"]).text, "html.parser")
    text = soup.get_text("\n", strip=True)
    lines = text.split("\n")

    data = {
        "subsektor": field_after(lines, "SubSektor"),
        "tanggal_berlaku": parse_tanggal(field_after(lines, "Tanggal Berlaku")),
        "abstrak": section("\n" + text, "Abstrak", ["Catatan", "Lampiran"]),
        "catatan": section("\n" + text, "Catatan", ["Abstrak", "Lampiran", "Tentang OJK"]),
    }

    # Lampiran PDF: hanya link ke folder dokumen regulasi (abaikan wa.link dll)
    utama = []
    for a in soup.find_all("a", href=True):
        href = urljoin(row["url_detail"], a["href"])
        if "/regulasi/documents/" not in href.lower() or not href.lower().endswith(".pdf"):
            continue
        fname = unquote(href.rsplit("/", 1)[-1])
        kind = classify(fname)
        path = download_pdf(href, RAW_DIR / kind / fname)
        if not path:
            continue
        if kind == "utama":
            utama.append(path)
        else:
            data[f"{kind}_pdf_path"] = str(path)

    if utama:
        if len(utama) > 1:
            print(f"   [info] {len(utama)} PDF utama, dipakai yang pertama: {utama[0].name}")
        data["pdf_path"] = str(utama[0])
        data["pdf_hash"] = md5(utama[0])
    else:
        print("   [warn] PDF utama tidak ditemukan")
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ulang", action="store_true", help="scrape ulang semua yang dipakai")
    args = ap.parse_args()

    conn = db.connect()
    where = "dipakai = 1" + ("" if args.ulang else " AND detail_scraped_at IS NULL")
    rows = conn.execute(f"SELECT id, nomor, judul, url_detail FROM regulasi WHERE {where}").fetchall()

    if not rows:
        print("Tidak ada yang perlu di-scrape. Sudah set dipakai = 1? (python curate.py list)")
        return

    print(f"{len(rows)} regulasi akan di-scrape detailnya\n")
    ok = 0
    for i, row in enumerate(rows, 1):
        print(f"[{i}/{len(rows)}] {row['nomor']} - {row['judul'][:60]}")
        try:
            data = scrape_one(row)
            db.update_detail(conn, row["id"], data)
            ok += 1
            print(f"   [ok] subsektor={data['subsektor']}, berlaku={data['tanggal_berlaku']}, "
                  f"faq={'ada' if data.get('faq_pdf_path') else '-'}")
        except Exception as e:
            print(f"   [error] {type(e).__name__}: {e}")
        time.sleep(DELAY)

    print(f"\n[done] {ok}/{len(rows)} berhasil")
    conn.close()


if __name__ == "__main__":
    main()