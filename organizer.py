#!/usr/bin/env python3
"""
organizer.py - tidy a messy folder, and take it all back if you don't like it.

Every run is recorded in <folder>/.organizer_history.json, so `undo`
can put each file exactly where it was. No dependencies (stdlib only).

    python organizer.py organize ~/Downloads --dry-run
    python organizer.py organize ~/Downloads
    python organizer.py history  ~/Downloads
    python organizer.py undo     ~/Downloads
    python organizer.py watch    ~/Downloads     # sort new downloads automatically
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

HISTORY_NAME = ".organizer_history.json"
MAX_RUNS = 500  # keep the history log from growing forever in watch mode

# Browsers use these names while a download is still in progress.
TEMP_SUFFIXES = {".crdownload", ".part", ".partial", ".tmp", ".download", ".opdownload"}

CATEGORIES = {
    "PDFs": {".pdf"},
    "Word Documents": {".doc", ".docx", ".odt", ".rtf"},
    "Text & Ebooks": {".txt", ".md", ".epub", ".mobi"},
    "Spreadsheets": {".xls", ".xlsx", ".csv", ".ods", ".tsv"},
    "Presentations": {".ppt", ".pptx", ".key", ".odp"},
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".heic", ".tiff", ".ico"},
    "Videos": {".mp4", ".mov", ".avi", ".mkv", ".wmv", ".flv", ".webm", ".m4v"},
    "Audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso"},  # WinRAR, 7-Zip...
    "Apps": {".exe", ".msi", ".dmg", ".pkg", ".deb", ".apk", ".appimage"},
    "Code": {".py", ".js", ".ts", ".html", ".css", ".java", ".c", ".cpp", ".go", ".rs", ".json", ".sh", ".ipynb"},
}


# ---------------------------------------------------------------- helpers

def file_time(path: Path) -> datetime:
    """When the file arrived: creation time on Windows, modified time elsewhere."""
    st = path.stat()
    return datetime.fromtimestamp(st.st_ctime if os.name == "nt" else st.st_mtime)


def category_for(path: Path) -> str:
    ext = path.suffix.lower()
    name = path.name.lower()
    if ext in CATEGORIES["Images"] and name.startswith(("screenshot", "screen shot", "snip")):
        return "Screenshots"
    for category, exts in CATEGORIES.items():
        if ext in exts:
            return category
    return "Other"


def subfolder_for(path: Path, mode: str, date_folders: bool = False) -> Path:
    if mode == "type":
        folder = Path(category_for(path))
        if date_folders:  # e.g. PDFs/2026-11
            folder = folder / f"{file_time(path):%Y-%m}"
        return folder
    if mode == "date":
        t = file_time(path)
        return Path(f"{t:%Y}") / f"{t:%m}"
    if mode == "ext":
        return Path(path.suffix.lower().lstrip(".").upper() or "NO_EXTENSION")
    raise ValueError(f"unknown mode: {mode}")


def unique_path(path: Path, reserved: set[Path]) -> Path:
    """Return a path that doesn't exist and isn't already planned: name (1).ext"""
    candidate, n = path, 1
    while candidate.exists() or candidate in reserved:
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return candidate


def make_dirs(directory: Path, created: list[Path]) -> None:
    """mkdir -p, remembering which directories we actually created."""
    missing = []
    while not directory.exists():
        missing.append(directory)
        directory = directory.parent
    for d in reversed(missing):
        d.mkdir()
        created.append(d)


def rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


# ---------------------------------------------------------------- history

def load_history(root: Path) -> dict:
    file = root / HISTORY_NAME
    if file.exists():
        return json.loads(file.read_text(encoding="utf-8"))
    return {"runs": []}


def save_history(root: Path, history: dict) -> None:
    file = root / HISTORY_NAME
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps(history, indent=2), encoding="utf-8")
    os.replace(tmp, file)  # atomic: never leaves a half-written log


# ---------------------------------------------------------------- organize

def plan_moves(root: Path, mode: str, recursive: bool, date_folders: bool = False,
               min_age: float = 0.0) -> list[tuple[Path, Path]]:
    """Work out (source, destination) pairs. Files younger than `min_age` seconds
    and unfinished downloads are left alone."""
    files = root.rglob("*") if recursive else root.iterdir()
    moves, reserved = [], set()
    for src in sorted(files):
        relative_parts = src.relative_to(root).parts
        if any(p.startswith(".") for p in relative_parts):  # hidden files/dirs, history file
            continue
        if src.suffix.lower() in TEMP_SUFFIXES:  # still downloading
            continue
        try:
            if not src.is_file() or src.is_symlink():
                continue
            if min_age and time.time() - src.stat().st_mtime < min_age:  # still being written
                continue
            target_dir = root / subfolder_for(src, mode, date_folders)
        except OSError:  # file vanished or was renamed mid-scan (browsers do this)
            continue
        if src.parent == target_dir:  # already where it belongs
            continue
        dst = unique_path(target_dir / src.name, reserved)
        reserved.add(dst)
        moves.append((src, dst))
    return moves


def organize(root: Path, mode: str = "type", dry_run: bool = False, recursive: bool = False,
             date_folders: bool = False, min_age: float = 0.0, quiet: bool = False) -> int:
    """Sort files. `quiet` is used by watch mode: no output unless something moved."""
    moves = plan_moves(root, mode, recursive, date_folders, min_age)
    if not moves:
        if not quiet:
            print("Nothing to organize.")
        return 0

    if dry_run:
        print(f"[dry run] {len(moves)} file(s) would be moved:")
        for src, dst in moves:
            print(f"  {rel(src, root)}  ->  {rel(dst, root)}")
        return len(moves)

    run = {
        "id": uuid.uuid4().hex[:8],
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "mode": mode,
        "moves": [],
        "created_dirs": [],
        "undone": None,
    }
    history = load_history(root)
    history["runs"].append(run)
    created: list[Path] = []
    failed = 0
    try:
        for src, dst in moves:
            try:
                make_dirs(dst.parent, created)
                shutil.move(str(src), str(dst))
            except OSError as e:  # e.g. file is open in another program: try again next time
                failed += 1
                print(f"  skipped {rel(src, root)}: {e.strerror or e}")
                continue
            run["moves"].append({"src": rel(src, root), "dst": rel(dst, root)})
            if quiet:
                print(f"[{datetime.now():%H:%M:%S}] {rel(src, root)}  ->  {rel(dst, root)}")
    finally:
        # Even if something crashes midway, what *did* move is recorded.
        for d in reversed(created):  # drop folders we made but never used
            try:
                d.rmdir()
            except OSError:
                pass
        run["created_dirs"] = [rel(d, root) for d in created if d.exists()]
        if not run["moves"]:
            history["runs"].remove(run)
        history["runs"] = history["runs"][-MAX_RUNS:]
        save_history(root, history)

    if run["moves"] and not quiet:
        note = f" ({failed} skipped)" if failed else ""
        print(f"Moved {len(run['moves'])} file(s){note}. Run id: {run['id']}  (undo with: undo {root})")
    return len(run["moves"])


def watch(root: Path, mode: str = "type", recursive: bool = False, date_folders: bool = False,
          interval: float = 5.0, settle: float = 5.0, max_cycles: int | None = None) -> None:
    """Sort what's there now, then keep checking for new files until Ctrl+C."""
    print(f"Watching {root}")
    print("New downloads will be sorted automatically. Close this window or press Ctrl+C to stop.")
    cycles = 0
    try:
        while max_cycles is None or cycles < max_cycles:
            organize(root, mode, False, recursive, date_folders, min_age=settle, quiet=True)
            cycles += 1
            if max_cycles is None or cycles < max_cycles:
                time.sleep(interval)
    except KeyboardInterrupt:
        print("\nStopped watching.")


# ---------------------------------------------------------------- undo

def find_run(history: dict, run_id: str | None) -> dict | None:
    runs = history["runs"]
    if run_id:
        return next((r for r in runs if r["id"] == run_id), None)
    return next((r for r in reversed(runs) if not r["undone"]), None)


def undo(root: Path, run_id: str | None = None, dry_run: bool = False) -> tuple[int, int]:
    history = load_history(root)
    run = find_run(history, run_id)
    if run is None:
        print("No matching run to undo." if run_id else "Nothing to undo.")
        return 0, 0
    if run["undone"]:
        print(f"Run {run['id']} was already undone on {run['undone']}.")
        return 0, 0

    restored = skipped = 0
    for move in reversed(run["moves"]):
        original, current = root / move["src"], root / move["dst"]
        if not current.exists():
            print(f"  skip (file no longer there): {move['dst']}")
            skipped += 1
            continue
        target = original
        if target.exists():  # something new took its old spot: never overwrite
            target = unique_path(original.with_name(f"{original.stem} (restored){original.suffix}"), set())
            print(f"  note: {move['src']} is occupied, restoring as {target.name}")
        if dry_run:
            print(f"  would restore {move['dst']}  ->  {rel(target, root)}")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(current), str(target))
        restored += 1

    if not dry_run:
        for d in reversed(run["created_dirs"]):  # children before parents
            try:
                (root / d).rmdir()  # only succeeds if empty
            except OSError:
                pass
        run["undone"] = datetime.now().isoformat(timespec="seconds")
        save_history(root, history)

    verb = "Would restore" if dry_run else "Restored"
    print(f"{verb} {restored} file(s), skipped {skipped}.")
    return restored, skipped


def show_history(root: Path) -> None:
    runs = load_history(root)["runs"]
    if not runs:
        print("No history yet.")
        return
    for r in runs:
        status = f"undone {r['undone']}" if r["undone"] else "active"
        print(f"{r['id']}  {r['timestamp']}  by {r['mode']:<5}  {len(r['moves']):>4} files  [{status}]")


# ---------------------------------------------------------------- CLI

def add_sort_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("folder", type=Path)
    p.add_argument("--by", choices=["type", "date", "ext"], default="type")
    p.add_argument("--date-folders", action="store_true",
                   help="inside each type folder, group by month, e.g. PDFs/2026-11")
    p.add_argument("--recursive", action="store_true", help="include files in subfolders")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Organize a folder - with undo.")
    sub = p.add_subparsers(dest="command", required=True)

    o = sub.add_parser("organize", help="sort files into subfolders, once")
    add_sort_options(o)
    o.add_argument("--dry-run", action="store_true", help="preview, change nothing")

    w = sub.add_parser("watch", help="keep running and sort new files as they arrive")
    add_sort_options(w)
    w.add_argument("--interval", type=float, default=5.0, help="seconds between checks (default 5)")
    w.add_argument("--settle", type=float, default=5.0,
                   help="ignore files changed in the last N seconds, so downloads can finish (default 5)")

    u = sub.add_parser("undo", help="reverse a previous run (default: the latest)")
    u.add_argument("folder", type=Path)
    u.add_argument("--run", help="run id from `history`")
    u.add_argument("--all", action="store_true", help="undo every active run, newest first")
    u.add_argument("--dry-run", action="store_true")

    h = sub.add_parser("history", help="list previous runs")
    h.add_argument("folder", type=Path)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.folder.expanduser().resolve()
    if not root.is_dir():
        print(f"Not a folder: {root}", file=sys.stderr)
        return 1
    if root == Path(root.anchor) or root == Path.home().resolve():
        print("Refusing to run on a filesystem root or your home folder. Pick a subfolder.", file=sys.stderr)
        return 1

    if args.command == "organize":
        organize(root, args.by, args.dry_run, args.recursive, args.date_folders)
    elif args.command == "watch":
        watch(root, args.by, args.recursive, args.date_folders, args.interval, args.settle)
    elif args.command == "undo":
        if args.all:
            if args.dry_run:
                print("--all can't be combined with --dry-run.", file=sys.stderr)
                return 1
            while undo(root) != (0, 0):
                pass
        else:
            undo(root, args.run, args.dry_run)
    else:
        show_history(root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
