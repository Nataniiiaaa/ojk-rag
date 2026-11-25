"""
Kurasi regulasi untuk RAG (tanpa perlu DB Browser).

Contoh:
    python curate.py cari "Perlindungan Konsumen"
    python curate.py cari "Pengaduan" "Konsumen"      # beberapa keyword (OR)
    python curate.py pakai 12 45 78                    # set dipakai = 1
    python curate.py batal 45                          # set dipakai = 0
    python curate.py list                              # lihat yang sudah dipilih
"""
import sys

import db


def show(rows):
    if not rows:
        print("(tidak ada hasil)")
        return
    for r in rows:
        tanda = "✔" if r["dipakai"] else " "
        print(f"[{tanda}] id={r['id']:<4} {r['tahun'] or '-':<5} {r['jenis'] or '-':<22} "
              f"{r['nomor']:<22} {r['judul']}")
    print(f"\n{len(rows)} baris")


def cari(conn, keywords):
    where = " OR ".join(["judul LIKE ?"] * len(keywords))
    params = [f"%{k}%" for k in keywords]
    rows = conn.execute(
        f"SELECT id, nomor, judul, jenis, tahun, dipakai FROM regulasi "
        f"WHERE {where} ORDER BY tahun DESC, id",
        params,
    ).fetchall()
    show(rows)


def set_dipakai(conn, ids, value):
    conn.executemany("UPDATE regulasi SET dipakai = ? WHERE id = ?",
                     [(value, int(i)) for i in ids])
    conn.commit()
    print(f"{len(ids)} regulasi di-set dipakai = {value}")
    list_dipakai(conn)


def list_dipakai(conn):
    rows = conn.execute(
        "SELECT id, nomor, judul, jenis, tahun, dipakai FROM regulasi "
        "WHERE dipakai = 1 ORDER BY tahun DESC"
    ).fetchall()
    show(rows)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd, args = sys.argv[1], sys.argv[2:]
    conn = db.connect()
    if cmd == "cari" and args:
        cari(conn, args)
    elif cmd == "pakai" and args:
        set_dipakai(conn, args, 1)
    elif cmd == "batal" and args:
        set_dipakai(conn, args, 0)
    elif cmd == "list":
        list_dipakai(conn)
    else:
        print(__doc__)
    conn.close()


if __name__ == "__main__":
    main()