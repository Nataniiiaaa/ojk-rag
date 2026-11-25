"""
Cek hasil scrape_detail.py sebelum lanjut ke chunking.

    pip install pymupdf
    python check_detail.py

Yang dicek:
1. Catatan tiap regulasi -> ada info "mencabut ..." ? (konfirmasi regulasi lama sudah diganti)
2. Semua PDF di data/raw/utama -> mana yang dipakai DB, mana yang belum (mis. lampiran)
3. Tiap PDF bisa diekstrak teksnya atau hasil scan (perlu OCR)
"""
import re
from pathlib import Path

import pymupdf

import db

RAW = Path("data/raw")


def pdf_info(path):
    """Return (jumlah halaman, jumlah karakter teks, karakter per halaman)."""
    with pymupdf.open(path) as doc:
        n_chars = sum(len(page.get_text()) for page in doc)
        pages = doc.page_count
    return pages, n_chars, n_chars / max(pages, 1)


def main():
    conn = db.connect()
    rows = conn.execute(
        "SELECT id, nomor, jenis, judul, catatan, pdf_path FROM regulasi "
        "WHERE dipakai = 1 ORDER BY id"
    ).fetchall()

    print("=" * 80)
    print("1. CATATAN (cari info pencabutan)")
    print("=" * 80)
    for r in rows:
        catatan = (r["catatan"] or "").replace("\n", " ")
        # Ambil ~250 karakter setelah kata "mencabut" (nomor regulasi mengandung titik,
        # jadi jangan potong per kalimat)
        cabut = re.findall(r"\bmencabut\b.{0,250}", catatan, re.I)
        print(f"\n[id={r['id']}] {r['jenis']} {r['nomor']}")
        if cabut:
            for c in cabut:
                print(f"   CABUT -> {c.strip()}")
        else:
            print(f"   (tidak ada kata 'mencabut') catatan: {catatan[:200] or '-'}")

    print("\n" + "=" * 80)
    print("2 & 3. FILE PDF")
    print("=" * 80)
    dipakai_db = {Path(r["pdf_path"]).name for r in rows if r["pdf_path"]}
    for kind in ["utama", "abstrak", "faq"]:
        folder = RAW / kind
        if not folder.exists():
            continue
        print(f"\n--- {kind}/ ---")
        for pdf in sorted(folder.glob("*.pdf")):
            try:
                pages, chars, per_page = pdf_info(pdf)
                scan = "  <-- KEMUNGKINAN SCAN, perlu OCR" if per_page < 200 else ""
                tanda = ""
                if kind == "utama":
                    tanda = "[DB]  " if pdf.name in dipakai_db else "[BELUM DIPAKAI] "
                print(f"   {tanda}{pdf.name}")
                print(f"         {pages} hal, {chars:,} karakter (~{per_page:,.0f}/hal){scan}")
            except Exception as e:
                print(f"   {pdf.name}: GAGAL dibuka ({e})")

    print("\n" + "=" * 80)
    print("4. PENCABUTAN DARI ISI PDF (pasal ketentuan penutup)")
    print("=" * 80)
    # Regulasi biasanya menulis di bagian akhir:
    # "Pada saat ... mulai berlaku, Peraturan ... Nomor xx ... dicabut dan dinyatakan tidak berlaku"
    for r in rows:
        if not r["pdf_path"] or not Path(r["pdf_path"]).exists():
            continue
        with pymupdf.open(r["pdf_path"]) as doc:
            text = " ".join(page.get_text() for page in doc)
        text = re.sub(r"\s+", " ", text)
        hits = re.findall(r"[^;:]{0,250}\bdicabut\b[^;:]{0,60}", text, re.I)
        print(f"\n[id={r['id']}] {r['jenis']} {r['nomor']}")
        if hits:
            for h in dict.fromkeys(x.strip() for x in hits):  # buang duplikat
                print(f"   - ...{h}")
        else:
            print("   (tidak ada kata 'dicabut')")
    conn.close()


if __name__ == "__main__":
    main()