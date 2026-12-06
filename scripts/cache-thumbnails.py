#!/usr/bin/env python3
"""Fill the GTK Photos preview cache for every file in the Explore list.

Uses the same folder and the same cache as the app
(``~/.cache/gtk-apps/gtk-photos/media``). Files that already have a preview
are skipped, so stopping and running this again continues where it left off.

    python3 cache-thumbnails.py
    python3 cache-thumbnails.py --workers 4
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.config_paths import config_file  # noqa: E402
from src.media_types import get_all_media_files_sorted_by_date  # noqa: E402
from src.thumbnailer import (  # noqa: E402
    THUMBNAIL_SIZE,
    generate_image_thumbnail,
    generate_video_thumbnail,
    media_thumbnail_dir,
    thumbnail_is_cached,
)

PAGE_SIZE = 100


def explore_directory() -> str:
    path = config_file()
    if not path.is_file():
        raise SystemExit(f"No GTK Photos config at {path}")
    config = json.loads(path.read_text(encoding="utf-8"))
    directory = (config.get("explore_directory") or config.get("photo_drive") or "").strip()
    if not directory:
        raise SystemExit(f"explore_directory is empty in {path}")
    if not Path(directory).is_dir():
        raise SystemExit(f"Explore folder does not exist: {directory}")
    return directory


def cache_one(item: tuple[str, bool]) -> str:
    filepath, is_video = item
    try:
        if thumbnail_is_cached(filepath, THUMBNAIL_SIZE):
            return "cached"
        pixbuf = (
            generate_video_thumbnail(filepath)
            if is_video
            else generate_image_thumbnail(filepath)
        )
        return "made" if pixbuf is not None else "failed"
    except Exception as exc:
        print(f"failed {filepath}: {exc}", file=sys.stderr)
        return "failed"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="How many previews to build at once (default 4)",
    )
    args = parser.parse_args()
    if args.workers < 1:
        raise SystemExit("--workers must be at least 1")

    directory = explore_directory()
    print(f"Scanning {directory}")
    files = get_all_media_files_sorted_by_date(directory)
    total = len(files)
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE if total else 1
    print(f"{total} files, {pages} pages of {PAGE_SIZE}")
    print(f"Cache: {media_thumbnail_dir()}")

    counts = {"cached": 0, "made": 0, "failed": 0}
    started = time.time()
    done = 0

    def report(force: bool = False) -> None:
        page = min(pages, (done + PAGE_SIZE - 1) // PAGE_SIZE) if done else 0
        if not force and done % PAGE_SIZE != 0 and done != total:
            return
        elapsed = max(1, int(time.time() - started))
        print(
            f"page {page}/{pages}  "
            f"{done}/{total}  "
            f"cached {counts['cached']}  "
            f"made {counts['made']}  "
            f"failed {counts['failed']}  "
            f"{elapsed}s",
            flush=True,
        )

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(cache_one, item) for item in files]
        try:
            for future in as_completed(futures):
                counts[future.result()] += 1
                done += 1
                report()
        except KeyboardInterrupt:
            print("\nStopped. Run the script again to continue from the cache.")
            pool.shutdown(wait=False, cancel_futures=True)
            return 130

    report(force=True)
    print(
        f"Done. cached {counts['cached']}, "
        f"made {counts['made']}, failed {counts['failed']}."
    )
    return 0 if counts["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
