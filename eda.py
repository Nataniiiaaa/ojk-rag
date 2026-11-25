# %% [markdown]
# # EDA - Regulasi OJK Sektor Perbankan
# Tujuan: lihat 576 regulasi di data/ojk.db paling banyak membahas apa,
# sebelum memilih tema untuk RAG.
# Install: pip install pandas matplotlib scikit-learn sentence-transformers ipykernel

# %% Setup
import re
import sqlite3
from collections import Counter
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

OUT = Path("data/eda")
OUT.mkdir(parents=True, exist_ok=True)

conn = sqlite3.connect("data/ojk.db")
df = pd.read_sql("SELECT id, nomor, judul, jenis, sektor_label, tahun FROM regulasi", conn)
conn.close()

df["tahun"] = pd.to_numeric(df["tahun"], errors="coerce")

# --- Normalisasi nomor ---
# Format nomor di web OJK beda-beda tergantung jenis:
#   POJK  -> "11 Tahun 2026"          (jenisnya cuma ada di kolom `jenis`)
#   SEOJK -> "23/SEOJK.06/2025"
#   PADK  -> "45/PADK.06/2025" atau "PADK 11 Tahun 2026"
# Jadi kode jenis diambil dari kolom `jenis`, angka & tahun dari `nomor`.
JENIS_SINGKAT = {
    "peraturan ojk": "POJK",
    "surat edaran ojk": "SEOJK",
    "peraturan adk": "PADK",
}


def singkat_jenis(jenis):
    j = str(jenis).strip().lower()
    return JENIS_SINGKAT.get(j, str(jenis).strip() if pd.notna(jenis) else "?")


def normalisasi_nomor(row):
    """Return (kode_dari_nomor, nomor_norm). Kode diambil dari POLA NOMOR dulu,
    karena kolom `jenis` di web kadang salah (mis. SEOJK dilabeli 'Undang-Undang').
      7/38/PBI/2005      -> PBI 7/38/2005
      15/6/DPNP          -> SEBI 15/6/DPNP        (SE Bank Indonesia, tanpa tahun)
      32/SEOJK.03/2025   -> SEOJK 32/2025
      2 /POJK.03/2016    -> POJK 2/2016
      17 Tahun 2026      -> POJK 17/2026          (kode dari kolom jenis)
      PADK 14 Tahun 2026 -> PADK 14/2026"""
    nomor = re.sub(r"\s+", " ", str(row["nomor"])).strip()
    nomor = re.sub(r"^(no\.?|nomor)\s*", "", nomor, flags=re.I)

    m = re.search(r"(\d+)\s*/\s*(\d+)\s*/\s*PBI\s*/\s*(\d{4})", nomor, re.I)
    if m:
        return "PBI", f"PBI {m[1]}/{m[2]}/{m[3]}"

    m = re.search(r"^(\d+)\s*/\s*(\d+)\s*/\s*([A-Za-z]{3,5})$", nomor)
    if m:  # SE Bank Indonesia: tahun-ke/nomor/kode departemen
        return "SEBI", f"SEBI {m[1]}/{m[2]}/{m[3].upper()}"

    m = re.search(r"(\d+)\s*[/.]\s*(SPEOJK|SEOJK|POJK|PADK)[^/]*?[/.]\s*(\d{4})", nomor, re.I)
    if m:
        kode = m[2].upper().replace("SPEOJK", "SEOJK")
        return kode, f"{kode} {m[1]}/{m[3]}"

    m = re.search(r"(PADK\s+)?(\d+)\s+tahun\s+(\d{4})", nomor, re.I)
    if m:
        kode = "PADK" if m[1] else singkat_jenis(row["jenis"])
        return kode, f"{kode} {m[2]}/{m[3]}"

    return singkat_jenis(row["jenis"]), nomor


df[["kode_nomor", "nomor_norm"]] = df.apply(
    lambda r: pd.Series(normalisasi_nomor(r)), axis=1)
df["kode_jenis"] = df["jenis"].apply(singkat_jenis)
# Label jenis di web vs pola nomor tidak cocok -> kemungkinan salah label di sumber
df["label_jenis_beda"] = (
    df["kode_nomor"].isin(["POJK", "SEOJK", "PADK", "PBI", "SEBI"])
    & (df["kode_jenis"].replace({"PPBI": "PBI"}) != df["kode_nomor"])
)
# Era regulator: sebelum 2014 pengawasan bank masih di Bank Indonesia
df["era"] = df["kode_nomor"].map({"PBI": "Bank Indonesia", "SEBI": "Bank Indonesia"}).fillna("OJK")

# Nama LEMBAGA (bukan topik) dibuang dulu. Kalau tidak, "Bank Pembiayaan Rakyat
# Syariah" ikut masuk topik "Pembiayaan", padahal itu nama jenis bank.
LEMBAGA = [
    r"bank (umum|pembiayaan rakyat|perkreditan rakyat|perekonomian rakyat)( syariah| konvensional)?",
    r"unit usaha syariah", r"bank indonesia", r"otoritas jasa keuangan",
    r"\b(pojk|seojk|pbi|ojk|bpr|bprs|bus|uus)\b",
    r"surat edaran", r"peraturan", r"perihal", r"tentang",
    r"perubahan (kedua |ketiga |keempat )?atas", r"nomor [\w./-]+",
]


def bersihkan_judul(judul):
    j = str(judul).lower()
    for pat in LEMBAGA:
        j = re.sub(pat, " ", j)
    return re.sub(r"\s+", " ", j).strip()


df["judul_bersih"] = df["judul"].apply(bersihkan_judul)

# Pola format nomor asli (buat lihat variasinya)
df["pola_nomor"] = (df["nomor"].astype(str)
                    .str.replace(r"\d+", "9", regex=True)
                    .str.replace(r"\.\d+", "", regex=True))
df["lintas_sektor"] = df["sektor_label"].fillna("").str.contains(",")
df["perubahan"] = df["judul"].str.contains(r"^Perubahan", case=False, regex=True)
print(f"Total regulasi: {len(df)}")
df.head()

# %% 1. Ringkasan umum
print("== Jenis regulasi ==")
print(df["jenis"].value_counts(dropna=False), "\n")

print("== Pola format nomor per jenis (9 = angka) ==")
print(df.groupby(["kode_jenis", "pola_nomor"]).size().sort_values(ascending=False), "\n")

print("== Contoh hasil normalisasi ==")
print(df[["nomor", "jenis", "nomor_norm"]].drop_duplicates("jenis").to_string(index=False), "\n")

print("== Nomor yang belum ternormalisasi (cek manual) ==")
aneh = df[df["nomor_norm"] == df["nomor"].str.strip()]
print(aneh[["nomor", "jenis"]].to_string(index=False) if len(aneh) else "(tidak ada)", "\n")

print("== Label jenis di web beda dengan pola nomor ==")
beda = df[df["label_jenis_beda"]]
print(beda[["nomor", "jenis", "kode_nomor"]].to_string(index=False) if len(beda) else "(tidak ada)", "\n")

print("== Era regulator ==")
print(df["era"].value_counts(), "\n")

print("== Lintas sektor ==")
print(df["lintas_sektor"].value_counts().rename({True: "lintas sektor", False: "khusus Perbankan"}), "\n")

print("== Judul 'Perubahan atas ...' (ada versi lama yang direvisi) ==")
print(df["perubahan"].sum(), "dari", len(df), "\n")

print("== Data kosong per kolom ==")
print(df.isna().sum())

# %% 2. Distribusi per tahun
per_tahun = df["tahun"].value_counts().sort_index()
ax = per_tahun.plot(kind="bar", figsize=(12, 4), color="#4C72B0")
ax.set_title("Jumlah regulasi Perbankan per tahun")
ax.set_xlabel("Tahun")
ax.set_ylabel("Jumlah")
plt.tight_layout()
plt.savefig(OUT / "per_tahun.png", dpi=120)
plt.show()

# %% 3. Kata paling sering di judul
STOPWORDS = {
    "dan", "atau", "atas", "tentang", "bagi", "yang", "di", "dalam", "dari", "untuk",
    "oleh", "serta", "ke", "pada", "dengan", "secara", "sebagai", "terhadap",
    "perubahan", "kedua", "ketiga", "keempat", "kelima", "nomor", "tahun",
    "peraturan", "surat", "edaran", "otoritas", "jasa", "keuangan", "ojk", "seojk",
    "pojk", "pelaksanaan", "penyelenggaraan", "ketentuan", "mengenai",
}


def tokens(text):
    words = re.findall(r"[a-zA-Z]+", str(text).lower())
    return [w for w in words if w not in STOPWORDS and len(w) > 2]


unigram = Counter(w for j in df["judul_bersih"] for w in tokens(j))
bigram = Counter(
    f"{a} {b}" for j in df["judul_bersih"] for a, b in zip(tokens(j), tokens(j)[1:])
)

print("== 25 kata paling sering ==")
for w, n in unigram.most_common(25):
    print(f"{n:4d}  {w}")

print("\n== 25 frasa 2 kata paling sering ==")
for w, n in bigram.most_common(25):
    print(f"{n:4d}  {w}")

# %% 4. Kategori topik berbasis keyword (rule-based)
# Urutan penting: kategori pertama yang cocok yang dipakai.
# Sesuaikan keyword setelah lihat hasil sel 3.
# Keyword dicocokkan per KATA UTUH (\b), bukan substring.

TOPIK = {
    "APU-PPT (anti pencucian uang)": ["pencucian uang", "pendanaan terorisme", "apu", "ppt"],
    "Teknologi Informasi & Digital": ["teknologi informasi", "digital", "siber", "elektronik",
                                      "layanan perbankan elektronik", "keamanan informasi"],
    "Konsumen & Nasabah": ["konsumen", "pengaduan", "nasabah", "pelindungan", "perlindungan", "edukasi"],
    "Manajemen Risiko": ["risiko", "stres", "rencana aksi pemulihan", "pemulihan"],
    "Permodalan & Likuiditas": ["modal", "likuiditas", "kecukupan", "leverage", "pengungkit", "pendanaan stabil"],
    "Kredit & Pembiayaan": ["kredit", "pembiayaan", "restrukturisasi", "penyediaan dana", "aset produktif", "kualitas aset"],
    "Tata Kelola & Kepatuhan": ["tata kelola", "direksi", "komisaris", "kepatuhan", "audit",
                                "remunerasi", "fit and proper", "uji kemampuan"],
    "Pelaporan & Transparansi": ["laporan", "pelaporan", "transparansi", "publikasi", "rencana bisnis"],
    "Perizinan & Kelembagaan": ["perizinan", "kelembagaan", "kantor", "pendirian", "penggabungan",
                                "peleburan", "konsolidasi", "kepemilikan", "kegiatan usaha"],
}
TOPIK_RE = {t: re.compile(r"\b(" + "|".join(map(re.escape, ks)) + r")\b") for t, ks in TOPIK.items()}


def kategori(judul):
    j = bersihkan_judul(judul)
    for topik, pat in TOPIK_RE.items():
        if pat.search(j):
            return topik
    return "Lainnya"


df["topik"] = df["judul"].apply(kategori)

print("== Topik per era (fokus ke kolom OJK = regulasi yang lebih baru) ==")
print(pd.crosstab(df["topik"], df["era"]).sort_values("OJK", ascending=False), "\n")
topik_count = df["topik"].value_counts()
print(topik_count)

ax = topik_count.sort_values().plot(kind="barh", figsize=(9, 5), color="#55A868")
ax.set_title("Kategori topik (keyword di judul)")
ax.set_xlabel("Jumlah regulasi")
plt.tight_layout()
plt.savefig(OUT / "topik_keyword.png", dpi=120)
plt.show()

# %% 5. Contoh judul per topik (cek apakah kategorinya masuk akal)
for topik in topik_count.index:
    sub = df[df["topik"] == topik].sort_values("tahun", ascending=False)
    print(f"\n=== {topik} ({len(sub)}) ===")
    for _, r in sub.head(5).iterrows():
        print(f"  [{int(r['tahun']) if pd.notna(r['tahun']) else '-'}] {r['nomor']}: {r['judul'][:90]}")

# %% 6. Clustering embedding judul 
# Pakai SentenceTransformers + KMeans. 
from sentence_transformers import SentenceTransformer
from sklearn.cluster import KMeans

K = 10  # jumlah cluster, coba 8-15
model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")  # paham bahasa Indonesia
# Pakai judul_bersih: tanpa nama lembaga, supaya cluster mengelompok per TOPIK,
# bukan per jenis bank (umum / syariah / BPR) seperti hasil versi lama.
emb = model.encode(df["judul_bersih"].tolist(), show_progress_bar=True, normalize_embeddings=True)

df["cluster"] = KMeans(n_clusters=K, random_state=42, n_init=10).fit_predict(emb)

for c in range(K):
    sub = df[df["cluster"] == c]
    top_words = Counter(w for j in sub["judul_bersih"] for w in tokens(j)).most_common(6)
    print(f"\n=== Cluster {c} ({len(sub)} regulasi) | {', '.join(w for w, _ in top_words)}")
    for j in sub["judul"].head(4):
        print(f"  - {j[:90]}")

# %% 7. Simpan hasil
df.drop(columns=[]).to_csv(OUT / "regulasi_eda.csv", index=False, encoding="utf-8-sig")
print(f"Disimpan: {OUT / 'regulasi_eda.csv'} (+ grafik .png di {OUT})")
