# TanyaOJK — OJK Banking IT Regulation RAG

Q&A assistant for Indonesian banking IT regulations issued by OJK (Otoritas Jasa Keuangan),
answering with references to the exact regulation and article (*pasal*).

> 🚧 Work in progress — data pipeline and EDA are done, RAG is next.
>
> Personal portfolio project. Not affiliated with or endorsed by OJK.

## Status

- [x] Scrape regulation listing from ojk.go.id (576 banking-sector regulations)
- [x] SQLite registry with incremental updates
- [x] EDA: regulation types, Bank Indonesia vs OJK era, topic clustering
- [x] Curation: 7 current IT & digital regulations
- [x] Detail scraping & PDF download (main text, abstract, FAQ)
- [x] Verify revoked regulations from the closing articles of newer ones
- [ ] Chunking per pasal
- [ ] Embedding + FAISS retrieval
- [ ] RAG app (Streamlit) with citations
- [ ] Evaluation (Hit@K) using official FAQ questions

**Pipeline:** scrape → SQLite → EDA → curate → PDF → chunking → FAISS → RAG

## Dataset

| | |
|---|---|
| Source | ojk.go.id regulation search, sector: Perbankan |
| Listings scraped | 576 (470 banking-only, 106 cross-sector) |
| Bank Indonesia era (PBI/SEBI) | 222 — excluded, most superseded by OJK regulations |
| Selected topic | Information Technology & Digital (all from the OJK era) |
| Curated corpus | 7 regulations, ~690 pages, ~1.2M characters |
| Evaluation material | 6 official FAQ documents |

### Curated regulations

| Regulation | Title |
|---|---|
| POJK 11/2022 | Penyelenggaraan Teknologi Informasi oleh Bank Umum |
| PADK 1/2026 | Penyelenggaraan Teknologi Informasi oleh Bank Umum (implementing rules) |
| SEOJK 29/2022 | Ketahanan dan Keamanan Siber bagi Bank Umum |
| POJK 21/2023 | Layanan Digital oleh Bank Umum |
| SEOJK 24/2023 | Penilaian Tingkat Maturitas Digital Bank Umum |
| POJK 34/2025 | Penyelenggaraan Teknologi Informasi oleh BPR dan BPRS |
| PADK 43/2025 | Penyelenggaraan Teknologi Informasi oleh BPR dan BPRS (implementing rules) |

Older regulations on the same topics (POJK 38/2016, POJK 13/2020, SEOJK 21/2017,
POJK 75/2016, SEOJK 15/2017, POJK 12/2018) were excluded after confirming in the
closing articles of the newer regulations that they are revoked (*dicabut*).

**Data quality note:** some regulation types on the website are mislabeled (e.g. an SEOJK
listed as "Undang-Undang"), so the type is derived from the regulation number pattern instead.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
playwright install chromium
```

## Usage

```bash
python scrape_listing.py --sektor Perbankan     # 1. listing -> data/ojk.db
python eda.py                                    # 2. exploratory analysis
python curate.py cari "Teknologi Informasi"      # 3. search regulations
python curate.py pakai <id> <id> ...             #    mark them for the corpus
python scrape_detail.py                          # 4. detail pages + PDFs -> data/raw/
python check_detail.py                           # 5. quality check + revocation check
```

## Tech stack

Python · Playwright · Requests · BeautifulSoup · SQLite · pandas · scikit-learn ·
SentenceTransformers · PyMuPDF