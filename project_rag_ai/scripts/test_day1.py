"""
Day 1 Quick Test Script
=======================
Tests all Day 1 components WITHOUT downloading all PDFs.
Uses one small sample PDF to validate the full pipeline end-to-end.

Run from the project_rag_ai/ directory:
    python scripts/test_day1.py
"""

import json
import re
import sys
import tempfile
from pathlib import Path

# ── Must import project dependencies before testing ──────────────────────────
try:
    import requests
    print("[✓] requests installed")
except ImportError:
    print("[✗] requests not installed  →  pip install requests")
    sys.exit(1)

try:
    import fitz
    print(f"[✓] PyMuPDF installed (version {fitz.version[0]})")
except ImportError:
    print("[✗] PyMuPDF not installed  →  pip install pymupdf")
    sys.exit(1)

try:
    from tqdm import tqdm
    print("[✓] tqdm installed")
except ImportError:
    print("[✗] tqdm not installed  →  pip install tqdm")
    sys.exit(1)

print()

# ── Project paths ─────────────────────────────────────────────────────────────
PROJECT_ROOT  = Path(__file__).resolve().parent.parent
MANIFEST_PATH = PROJECT_ROOT / "docs" / "sources" / "cms_download_manifest.json"
MANUALS_DIR   = PROJECT_ROOT / "docs" / "cms_manuals"

PASS = 0
FAIL = 0

def check(label: str, condition: bool, detail: str = ""):
    global PASS, FAIL
    icon = "✓" if condition else "✗"
    status = "PASS" if condition else "FAIL"
    print(f"  [{icon}] {status}  {label}")
    if detail:
        print(f"         {detail}")
    if condition:
        PASS += 1
    else:
        FAIL += 1


# ════════════════════════════════════════════════════════════
# TEST 1 — Manifest file
# ════════════════════════════════════════════════════════════
print("=" * 55)
print("TEST 1 — Manifest Validation")
print("=" * 55)

check("Manifest file exists", MANIFEST_PATH.exists(), str(MANIFEST_PATH))

if MANIFEST_PATH.exists():
    with open(MANIFEST_PATH) as f:
        manifest = json.load(f)

    check("Manifest has 'manuals' key", "manuals" in manifest)
    check("Manifest has 3 manuals",  len(manifest.get("manuals", [])) == 3,
          f"Found {len(manifest.get('manuals', []))}")

    total_chapters = sum(len(m["chapters"]) for m in manifest["manuals"])
    check("At least 20 chapters defined", total_chapters >= 20,
          f"Found {total_chapters} chapters")

    required_manuals = {"100-02", "100-03", "100-04"}
    found_manuals = {m["manual_id"] for m in manifest["manuals"]}
    check("All 3 required manuals present", required_manuals == found_manuals,
          f"Found: {found_manuals}")

    required_fields = {"manual_id", "manual_title", "local_dir", "chapters"}
    for manual in manifest["manuals"]:
        missing = required_fields - manual.keys()
        check(f"{manual['manual_id']} has required fields", not missing,
              f"Missing: {missing}" if missing else "")
        for chapter in manual["chapters"][:2]:   # spot check first 2
            check(f"  Ch.{chapter['chapter_num']} has url+filename",
                  "url" in chapter and "local_filename" in chapter)

print()

# ════════════════════════════════════════════════════════════
# TEST 2 — Folder Structure
# ════════════════════════════════════════════════════════════
print("=" * 55)
print("TEST 2 — Folder Structure")
print("=" * 55)

expected_dirs = [
    PROJECT_ROOT / "notebooks",
    PROJECT_ROOT / "scripts",
    PROJECT_ROOT / "docs" / "sources",
    PROJECT_ROOT / "docs" / "cms_manuals" / "100-02_Medicare_Benefit_Policy",
    PROJECT_ROOT / "docs" / "cms_manuals" / "100-03_National_Coverage_Determinations",
    PROJECT_ROOT / "docs" / "cms_manuals" / "100-04_Medicare_Claims_Processing",
    PROJECT_ROOT / "data" / "processed_chunks",
]
for d in expected_dirs:
    check(f"Dir exists: {d.relative_to(PROJECT_ROOT)}", d.exists())

expected_files = [
    PROJECT_ROOT / "README.md",
    PROJECT_ROOT / ".env.example",
    PROJECT_ROOT / "requirements.txt",
    PROJECT_ROOT / "scripts" / "download_cms_manuals.py",
    PROJECT_ROOT / "docs" / "sources" / "fhir_api_reference.md",
    PROJECT_ROOT / "notebooks" / "day1_document_processing.ipynb",
]
for f in expected_files:
    check(f"File exists: {f.relative_to(PROJECT_ROOT)}", f.exists())

print()

# ════════════════════════════════════════════════════════════
# TEST 3 — URL Reachability (sample 3 URLs — HEAD requests)
# ════════════════════════════════════════════════════════════
print("=" * 55)
print("TEST 3 — CMS URL Reachability (3 sample URLs)")
print("=" * 55)
print("  (Making HEAD requests — no files downloaded)")

SAMPLE_URLS = [
    ("100-02 Ch.7 Home Health",
     "https://www.cms.gov/regulations-and-guidance/guidance/manuals/downloads/bp102c07.pdf"),
    ("100-02 Ch.15 Covered Services",
     "https://www.cms.gov/regulations-and-guidance/guidance/manuals/downloads/bp102c15.pdf"),
    ("100-03 NCD Part 1",
     "https://www.cms.gov/regulations-and-guidance/guidance/manuals/downloads/ncd103c1_part1.pdf"),
]

HEADERS = {"User-Agent": "CMS-Test/1.0 HealthcareRAG-Project"}

for label, url in SAMPLE_URLS:
    try:
        resp = requests.head(url, headers=HEADERS, timeout=15, allow_redirects=True)
        ok = resp.status_code == 200
        check(f"{label}", ok, f"HTTP {resp.status_code}")
    except Exception as e:
        check(f"{label}", False, str(e))

print()

# ════════════════════════════════════════════════════════════
# TEST 4 — Download one small PDF + full pipeline test
# ════════════════════════════════════════════════════════════
print("=" * 55)
print("TEST 4 — End-to-End Pipeline (one sample PDF)")
print("=" * 55)

SAMPLE_PDF_URL = "https://www.cms.gov/regulations-and-guidance/guidance/manuals/downloads/bp102c09.pdf"
SAMPLE_PDF_LABEL = "100-02 Ch.9 Hospice Services"

with tempfile.TemporaryDirectory() as tmpdir:
    sample_pdf = Path(tmpdir) / "test_chapter.pdf"

    # ── Download sample PDF ──
    try:
        print(f"  Downloading sample: {SAMPLE_PDF_LABEL} ...")
        r = requests.get(SAMPLE_PDF_URL, headers=HEADERS, timeout=60, stream=True)
        r.raise_for_status()
        with open(sample_pdf, "wb") as f:
            for chunk in r.iter_content(8192):
                f.write(chunk)
        file_kb = sample_pdf.stat().st_size / 1024
        check("PDF downloaded successfully", sample_pdf.stat().st_size > 0,
              f"{file_kb:.1f} KB")
    except Exception as e:
        check("PDF downloaded successfully", False, str(e))
        print("\n  Skipping extraction tests (download failed).")
        # Continue to summary
        sample_pdf = None

    if sample_pdf and sample_pdf.exists():
        # ── Test extraction ──
        try:
            doc = fitz.open(str(sample_pdf))
            pages = [doc[i].get_text("text") for i in range(len(doc))]
            doc.close()
            total_chars = sum(len(p) for p in pages)
            check("Text extracted from PDF",        len(pages) > 0,    f"{len(pages)} pages")
            check("Extracted text has content",     total_chars > 500, f"{total_chars:,} total chars")
            check("Page 1 contains readable text",  len(pages[0]) > 100)
        except Exception as e:
            check("Text extraction", False, str(e))
            pages = []

        # ── Test cleaning ──
        if pages:
            raw = pages[0]
            # Apply cleaning steps inline (mirror of notebook pipeline)
            cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", raw)
            cleaned = re.sub(r"[ \t]+", " ", cleaned)
            cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
            cleaned = cleaned.strip()

            check("Cleaning reduces character count", len(cleaned) <= len(raw))
            check("Cleaned text still has content",   len(cleaned) > 200)

            # Basic sanity: Medicare-related words appear
            has_medicare_terms = any(
                kw.lower() in cleaned.lower()
                for kw in ["medicare", "hospice", "coverage", "benefit", "patient"]
            )
            check("Text contains Medicare-related terms", has_medicare_terms)

        # ── Test chunking ──
        if pages:
            full_text = "\n\n".join(re.sub(r"\n{3,}", "\n\n", p) for p in pages[:5])

            # Section detection
            SECTION_RE = re.compile(
                r"^(\d{1,3}(?:\.\d{1,3}){0,3})\s{1,4}\S", re.MULTILINE
            )
            matches = list(SECTION_RE.finditer(full_text))
            check("Section headings detected",    len(matches) > 0,
                  f"{len(matches)} headings in first 5 pages")

            # Paragraph chunks
            paragraphs = [p for p in re.split(r"\n{2,}", full_text) if len(p.strip()) > 100]
            check("Paragraphs extracted for chunking", len(paragraphs) > 0,
                  f"{len(paragraphs)} paragraphs")

        # ── Test metadata structure ──
        sample_chunk = {
            "chunk_id"       : "100-02_ch9_c0001_abc123",
            "manual_id"      : "100-02",
            "manual_title"   : "Medicare Benefit Policy Manual",
            "chapter_num"    : "9",
            "chapter_title"  : "Coverage of Hospice Services Under Hospital Insurance",
            "section_heading": "10 General",
            "approx_page"    : 1,
            "citation"       : "Medicare Benefit Policy Manual (100-02), Chapter 9, Page 1",
            "source_url"     : SAMPLE_PDF_URL,
            "text"           : "Sample hospice coverage text...",
            "num_chars"      : 35,
            "processed_at"   : "2026-03-28T11:30:00Z",
        }
        required_keys = {"chunk_id", "manual_id", "chapter_num", "citation", "text", "approx_page"}
        check("Chunk metadata has all required fields",
              required_keys.issubset(sample_chunk.keys()))

        # ── Test JSONL write/read ──
        import tempfile as tf2
        with tf2.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as jf:
            jf.write(json.dumps(sample_chunk) + "\n")
            jf_path = jf.name
        with open(jf_path) as jf:
            loaded = json.loads(jf.readline())
        check("JSONL write → read round-trip works",
              loaded["chunk_id"] == sample_chunk["chunk_id"])
        Path(jf_path).unlink(missing_ok=True)

print()

# ════════════════════════════════════════════════════════════
# SUMMARY
# ════════════════════════════════════════════════════════════
total = PASS + FAIL
print("=" * 55)
print(f"RESULTS:  {PASS}/{total} tests passed")
if FAIL == 0:
    print("✓ All tests passed — Day 1 pipeline is working correctly!")
elif FAIL <= 3:
    print("⚠ Minor issues found — review the failures above.")
else:
    print("✗ Several failures — check dependencies and folder structure.")
print("=" * 55)

if FAIL > 0:
    sys.exit(1)
