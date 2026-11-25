"""
"""
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path("data/ojk.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS regulasi (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    url_detail    TEXT NOT NULL UNIQUE,      -- kunci unik: 1 halaman = 1 regulasi
    nomor         TEXT,
    judul         TEXT,
    jenis         TEXT,                      -- Peraturan OJK / Surat Edaran OJK / Peraturan ADK
    sektor_label  TEXT,                      -- sektor yang tertulis di tabel hasil
    sektor_filter TEXT,                      -- sektor yang dipilih saat scraping
    tahun         TEXT,
    status        TEXT DEFAULT 'aktif',      -- aktif / dicabut (diisi manual)
    dipakai       INTEGER DEFAULT 0,         -- 1 = masuk RAG (kurasi manual)
    pdf_path      TEXT,                      -- PDF utama (teks lengkap)
    pdf_hash      TEXT,                      -- MD5, untuk deteksi PDF berubah
    first_seen    TEXT,
    last_seen     TEXT
);

CREATE TABLE IF NOT EXISTS chunks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    regulasi_id  INTEGER NOT NULL REFERENCES regulasi(id) ON DELETE CASCADE,
    pasal        TEXT,
    text         TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_regulasi_sektor ON regulasi(sektor_filter);
CREATE INDEX IF NOT EXISTS idx_chunks_regulasi ON chunks(regulasi_id);
"""

# Kolom tambahan dari tahap 2 (scrape_detail.py).
# Ditambahkan otomatis ke DB lama tanpa menghapus data.
EXTRA_COLUMNS = {
    "subsektor": "TEXT",
    "tanggal_berlaku": "TEXT",     # ISO: 2027-09-21
    "abstrak": "TEXT",
    "catatan": "TEXT",             # sering berisi info "mencabut POJK xx"
    "abstrak_pdf_path": "TEXT",
    "faq_pdf_path": "TEXT",
    "detail_scraped_at": "TEXT",
}


def connect(db_path=DB_PATH):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row          # hasil query bisa diakses row["judul"]
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def _migrate(conn):
    existing = {r["name"] for r in conn.execute("PRAGMA table_info(regulasi)")}
    for col, typ in EXTRA_COLUMNS.items():
        if col not in existing:
            conn.execute(f"ALTER TABLE regulasi ADD COLUMN {col} {typ}")
    conn.commit()


def now():
    return datetime.now().isoformat(timespec="seconds")


def upsert_regulasi(conn, rows):
    """Insert regulasi baru, update metadata yang sudah ada.
    Kolom hasil kurasi manual (status, dipakai) TIDAK ditimpa.
    Return: jumlah regulasi baru."""
    ts = now()
    existing = {r["url_detail"] for r in conn.execute("SELECT url_detail FROM regulasi")}
    new_count = sum(1 for r in rows if r["url_detail"] not in existing)

    conn.executemany(
        """
        INSERT INTO regulasi
            (url_detail, nomor, judul, jenis, sektor_label, sektor_filter, tahun,
             first_seen, last_seen)
        VALUES
            (:url_detail, :nomor, :judul, :jenis, :sektor_label, :sektor_filter, :tahun,
             :ts, :ts)
        ON CONFLICT(url_detail) DO UPDATE SET
            nomor         = excluded.nomor,
            judul         = excluded.judul,
            jenis         = excluded.jenis,
            sektor_label  = excluded.sektor_label,
            sektor_filter = excluded.sektor_filter,
            tahun         = excluded.tahun,
            last_seen     = excluded.last_seen
        """,
        [{**r, "ts": ts} for r in rows],
    )
    conn.commit()
    return new_count


def update_detail(conn, reg_id, data):
    """Simpan hasil scrape halaman detail ke baris regulasi."""
    data = {**data, "detail_scraped_at": now(), "id": reg_id}
    cols = [k for k in data if k != "id"]
    sets = ", ".join(f"{c} = :{c}" for c in cols)
    conn.execute(f"UPDATE regulasi SET {sets} WHERE id = :id", data)
    conn.commit()


def not_seen_since(conn, sektor, ts):
    """Regulasi sektor ini yang tidak muncul di scraping terakhir
    -> kandidat dicabut / dihapus dari web. Cek manual."""
    return conn.execute(
        "SELECT nomor, judul FROM regulasi WHERE sektor_filter = ? AND last_seen < ?",
        (sektor, ts),
    ).fetchall()