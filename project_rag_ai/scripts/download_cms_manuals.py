"""
CMS Manual Downloader
=====================
Downloads selected CMS Internet-Only Manuals (IOMs) as PDFs based on the
cms_download_manifest.json registry. Supports:
  - Retry logic (3 attempts, exponential backoff)
  - Idempotency (skips already-downloaded files)
  - Download logging to download_log.jsonl
  - File integrity check (zero-byte detection)

Usage:
    python scripts/download_cms_manuals.py

Output:
    docs/cms_manuals/<manual_dir>/<filename>.pdf
    docs/sources/download_log.jsonl
"""

import json
import os
import time
import hashlib
import logging
import requests
from datetime import datetime
from pathlib import Path

# ── Configuration ──────────────────────────────────────────────────────────────
BASE_DIR       = Path(__file__).resolve().parent.parent          # project_rag_ai/
MANIFEST_PATH  = BASE_DIR / "docs" / "sources" / "cms_download_manifest.json"
LOG_PATH       = BASE_DIR / "docs" / "sources" / "download_log.jsonl"

MAX_RETRIES    = 3
BACKOFF_BASE   = 2          # seconds; retries at 2s, 4s, 8s
REQUEST_TIMEOUT = 60        # seconds per request
CHUNK_SIZE     = 8192       # bytes streamed per read cycle

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; CMS-Downloader/1.0; "
        "Healthcare-RAG-Project; +https://github.com)"
    )
}

# ── Logging setup ───────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ── Helpers ────────────────────────────────────────────────────────────────────

def load_manifest(manifest_path: Path) -> dict:
    """Load and validate the CMS download manifest."""
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    logger.info(f"Loaded manifest: {len(manifest['manuals'])} manuals")
    return manifest


def append_log(log_path: Path, entry: dict) -> None:
    """Append a JSON log entry to the JSONL log file."""
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def md5_file(path: Path) -> str:
    """Compute MD5 hash of a file for integrity reference."""
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def download_pdf(url: str, dest_path: Path) -> dict:
    """
    Download a single PDF with retry + exponential backoff.

    Returns a result dict with keys:
        status   : "skipped" | "success" | "failed"
        url      : str
        path     : str
        size_kb  : float | None
        md5      : str | None
        error    : str | None
        attempts : int
    """
    result = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "url": url,
        "path": str(dest_path),
        "status": None,
        "size_kb": None,
        "md5": None,
        "error": None,
        "attempts": 0,
    }

    # ── Idempotency check ──
    if dest_path.exists() and dest_path.stat().st_size > 0:
        logger.info(f"  [SKIP] Already exists: {dest_path.name}")
        result["status"] = "skipped"
        result["size_kb"] = round(dest_path.stat().st_size / 1024, 1)
        result["md5"] = md5_file(dest_path)
        return result

    dest_path.parent.mkdir(parents=True, exist_ok=True)

    # ── Download with retries ──
    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        result["attempts"] = attempt
        try:
            logger.info(f"  [GET] {url}  (attempt {attempt}/{MAX_RETRIES})")
            response = requests.get(
                url,
                headers=HEADERS,
                timeout=REQUEST_TIMEOUT,
                stream=True,
            )
            response.raise_for_status()

            # Stream to disk
            with open(dest_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    if chunk:
                        f.write(chunk)

            # Integrity check: reject zero-byte files
            file_size = dest_path.stat().st_size
            if file_size == 0:
                dest_path.unlink()
                raise ValueError("Downloaded file is 0 bytes — likely a redirect/error page.")

            result["status"] = "success"
            result["size_kb"] = round(file_size / 1024, 1)
            result["md5"] = md5_file(dest_path)
            logger.info(f"  [OK]   {dest_path.name}  ({result['size_kb']} KB)")
            return result

        except Exception as exc:
            last_error = str(exc)
            logger.warning(f"  [WARN] Attempt {attempt} failed: {exc}")
            if dest_path.exists():
                dest_path.unlink(missing_ok=True)   # clean partial file
            if attempt < MAX_RETRIES:
                sleep_time = BACKOFF_BASE ** attempt
                logger.info(f"  [WAIT] Retrying in {sleep_time}s ...")
                time.sleep(sleep_time)

    result["status"] = "failed"
    result["error"] = last_error
    logger.error(f"  [FAIL] {dest_path.name}: {last_error}")
    return result


# ── Main ───────────────────────────────────────────────────────────────────────

def run_downloads() -> None:
    """Main entry point — iterate manifest, download all chapters."""
    manifest = load_manifest(MANIFEST_PATH)

    total    = sum(len(m["chapters"]) for m in manifest["manuals"])
    success  = 0
    skipped  = 0
    failed   = 0
    failed_items = []

    logger.info(f"Starting download of {total} PDFs across {len(manifest['manuals'])} manuals\n")

    for manual in manifest["manuals"]:
        manual_id    = manual["manual_id"]
        manual_title = manual["manual_title"]
        local_dir    = BASE_DIR / manual["local_dir"]

        logger.info(f"{'─'*60}")
        logger.info(f"Manual {manual_id}: {manual_title}")
        logger.info(f"  → {local_dir}")
        logger.info(f"  Chapters: {len(manual['chapters'])}")
        logger.info(f"{'─'*60}")

        for chapter in manual["chapters"]:
            dest_path = local_dir / chapter["local_filename"]
            result = download_pdf(chapter["url"], dest_path)

            # Enrich log entry with manual/chapter metadata
            result["manual_id"]      = manual_id
            result["manual_title"]   = manual_title
            result["chapter_num"]    = str(chapter["chapter_num"])
            result["chapter_title"]  = chapter["chapter_title"]
            append_log(LOG_PATH, result)

            if result["status"] == "success":
                success += 1
            elif result["status"] == "skipped":
                skipped += 1
            else:
                failed += 1
                failed_items.append(f"{manual_id} Ch.{chapter['chapter_num']}: {chapter['chapter_title']}")

    # ── Summary ──
    logger.info(f"\n{'═'*60}")
    logger.info(f"DOWNLOAD COMPLETE")
    logger.info(f"  Total  : {total}")
    logger.info(f"  Success: {success}")
    logger.info(f"  Skipped: {skipped} (already existed)")
    logger.info(f"  Failed : {failed}")
    if failed_items:
        logger.warning("  Failed items:")
        for item in failed_items:
            logger.warning(f"    ✗ {item}")
    logger.info(f"  Log    : {LOG_PATH}")
    logger.info(f"{'═'*60}")

    if failed > 0:
        logger.warning(
            "\nSome downloads failed. This may be because CMS updated their file paths. "
            "Check the URLs in cms_download_manifest.json and re-run the script — "
            "it will skip already-downloaded files."
        )


def validate_manifest_urls() -> None:
    """
    Lightweight URL validation — check HTTP status of each manifest URL
    WITHOUT downloading the file. Useful for pre-flight checks.
    Run with: python download_cms_manuals.py --validate
    """
    manifest = load_manifest(MANIFEST_PATH)
    logger.info("Running URL validation (HEAD requests only) ...\n")
    all_ok = True
    for manual in manifest["manuals"]:
        for chapter in manual["chapters"]:
            url = chapter["url"]
            try:
                resp = requests.head(url, headers=HEADERS, timeout=15, allow_redirects=True)
                status = resp.status_code
                flag = "✓" if status == 200 else "✗"
                logger.info(f"  [{flag}] {status}  {chapter['local_filename']}")
                if status != 200:
                    all_ok = False
            except Exception as e:
                logger.warning(f"  [✗] ERROR  {chapter['local_filename']}: {e}")
                all_ok = False
    if all_ok:
        logger.info("\nAll URLs are reachable ✓")
    else:
        logger.warning("\nSome URLs returned errors. Update the manifest before downloading.")


if __name__ == "__main__":
    import sys
    if "--validate" in sys.argv:
        validate_manifest_urls()
    else:
        run_downloads()
