"""
Tahap 1: Scrape LISTING regulasi OJK per sektor -> SQLite (data/ojk.db).
Metadata saja, belum download PDF.

Setup (sekali):
    pip install playwright
    playwright install chromium

Jalankan:
    python scrape_listing.py --sektor Perbankan
    python scrape_listing.py --sektor Perbankan --headful   # lihat browsernya jalan

Di-run ulang kapan saja untuk update: regulasi baru ditambahkan,
yang lama di-update, kolom kurasi (status, dipakai) tidak berubah.
"""
import argparse
import re
import time
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright, Error as PWError

import db

SEARCH_URL = "https://ojk.go.id/id/Regulasi/Default.aspx"
BASE = "https://ojk.go.id"
PREFIX = "ctl00$PlaceHolderMain$ctl01$"
SEL_SEKTOR = f'select[name="{PREFIX}DropDownListSektor"]'
SEL_CARI = f'input[name="{PREFIX}ButtonSearch"]'


def parse_rows(page):
    """Ambil baris tabel hasil. Kolom 1 = nomor, kolom 2 = judul (link) + baris info
    'Jenis · Sektor · Tahun'."""
    rows = []
    for tr in page.query_selector_all("table tr"):
        tds = tr.query_selector_all("td")
        if len(tds) < 2:
            continue  # header / baris pager
        link = tds[1].query_selector("a")
        if not link:
            continue
        judul = link.inner_text().strip()
        info = tds[1].inner_text().replace(judul, "").strip()
        parts = [p.strip() for p in re.split(r"[·•]", info) if p.strip()]
        rows.append({
            "nomor": tds[0].inner_text().strip(),
            "judul": judul,
            "jenis": parts[0] if len(parts) > 0 else None,
            "sektor_label": parts[1] if len(parts) > 1 else None,
            "tahun": parts[2] if len(parts) > 2 else None,
            "url_detail": urljoin(BASE, link.get_attribute("href") or ""),
        })
    return rows


def safe_parse(page, retries=10, wait=1.0):
    """Postback me-reload seluruh halaman. Kalau parse jalan saat halaman masih
    reload -> error 'Cannot find context'. Tunggu sebentar lalu coba lagi."""
    for _ in range(retries):
        try:
            page.wait_for_load_state("domcontentloaded")
            return parse_rows(page)
        except PWError:
            time.sleep(wait)
    raise RuntimeError("Gagal membaca tabel setelah beberapa percobaan")


def first_url(page):
    try:
        rows = parse_rows(page)
        return rows[0]["url_detail"] if rows else None
    except PWError:
        return None


def wait_for_new_page(page, old_first_url, timeout=30):
    """Tunggu sampai isi tabel berubah (baris pertama beda dari sebelumnya)."""
    start = time.time()
    while time.time() - start < timeout:
        url = first_url(page)
        if url and url != old_first_url:
            return True
        time.sleep(0.5)
    return False


def go_next(page, current_page):
    """Pager tampil per blok 10 halaman: 1 2 ... 10 [...] lalu [...] 11 ... 20 [...].
    1) Klik nomor halaman berikutnya kalau terlihat.
    2) Kalau tidak ada (akhir blok), klik '...' PALING KANAN untuk ke blok berikutnya.
    Return False kalau tidak ada keduanya (halaman terakhir)."""
    el = page.query_selector(f'a:text-is("{current_page + 1}")')
    if el and el.is_visible():
        el.click()
        return True

    dots = [d for d in page.query_selector_all('a:text-is("...")') if d.is_visible()]
    if dots:
        # Di blok pertama hanya ada 1 '...' (kanan); di blok berikutnya ada 2
        # (kiri = mundur, kanan = maju). Selalu ambil yang paling kanan.
        dots[-1].click()
        return True
    return False


def scrape(sektor, headful=False, max_pages=500, delay=1.5):
    all_rows, seen = [], set()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headful)
        page = browser.new_page(user_agent="Mozilla/5.0 (student research project)")
        try:
            page.goto(SEARCH_URL, wait_until="networkidle")
            unfiltered_first = first_url(page)  # isi tabel SEBELUM filter

            page.select_option(SEL_SEKTOR, label=sektor)
            page.click(SEL_CARI)
            # Pastikan tabel sudah berganti ke hasil filter, bukan daftar awal
            if not wait_for_new_page(page, unfiltered_first):
                raise RuntimeError("Hasil filter tidak muncul setelah klik Cari")

            for n in range(1, max_pages + 1):
                rows = safe_parse(page)
                new = [r for r in rows if r["url_detail"] not in seen]
                if not new:
                    print(f"[stop] halaman {n} tidak ada data baru")
                    break
                for r in new:
                    seen.add(r["url_detail"])
                    r["sektor_filter"] = sektor
                all_rows.extend(new)
                print(f"[ok] halaman {n}: {len(new)} regulasi (total {len(all_rows)})")

                time.sleep(delay)
                if not go_next(page, n):
                    print("[stop] tidak ada halaman berikutnya")
                    break
                if not wait_for_new_page(page, rows[0]["url_detail"]):
                    print("[stop] halaman berikutnya tidak ter-load (timeout)")
                    break

        except Exception as e:
            # Jangan buang hasil yang sudah didapat
            print(f"[error] {type(e).__name__}: {e}")
            print(f"[info] menyimpan {len(all_rows)} data yang sudah terkumpul")
        finally:
            browser.close()

    return all_rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sektor", default="Perbankan")
    ap.add_argument("--headful", action="store_true", help="tampilkan browser")
    args = ap.parse_args()

    run_started = db.now()
    rows = scrape(args.sektor, headful=args.headful)
    if not rows:
        print("[warn] tidak ada data - cek selector tabel / filter")
        return

    # Satu regulasi bisa lintas sektor: "Perbankan, Pasar Modal, IKNB".
    # Simpan kalau sektor filter ADA di daftar itu; buang kalau sama sekali tidak ada.
    def punya_sektor(r):
        label = r["sektor_label"] or ""
        return args.sektor in [s.strip() for s in label.split(",")]

    lintas = [r for r in rows if punya_sektor(r) and "," in (r["sektor_label"] or "")]
    beda = [r for r in rows if r["sektor_label"] and not punya_sektor(r)]
    if lintas:
        print(f"[info] {len(lintas)} regulasi lintas sektor (tetap disimpan)")
    if beda:
        print(f"[warn] {len(beda)} baris tidak mengandung sektor {args.sektor} -> tidak disimpan:")
        for r in beda[:10]:
            print(f"   - {r['nomor']} ({r['sektor_label']})")
        rows = [r for r in rows if r not in beda]

    conn = db.connect()
    new_count = db.upsert_regulasi(conn, rows)
    total = conn.execute(
        "SELECT COUNT(*) FROM regulasi WHERE sektor_filter = ?", (args.sektor,)
    ).fetchone()[0]
    print(f"[done] {len(rows)} disimpan, {new_count} baru, total {total} di DB")

    hilang = db.not_seen_since(conn, args.sektor, run_started)
    if hilang:
        print(f"[info] {len(hilang)} regulasi tidak muncul lagi di web (cek apakah dicabut):")
        for r in hilang:
            print(f"   - {r['nomor']}: {r['judul']}")
    conn.close()


if __name__ == "__main__":
    main()