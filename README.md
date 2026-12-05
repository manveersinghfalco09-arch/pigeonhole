# file-organizer

Tidy a messy folder in one command, and **undo it** if you don't like the result.

Most organizers move your files and leave you to fix it by hand. This one logs every move, so `undo` puts each file back exactly where it was.

- Zero dependencies (Python 3.9+ standard library only)
- `--dry-run` to preview before anything moves
- Never overwrites: name clashes become `file (1).pdf`
- Undo is safe too: if something new took a file's old spot, the restored file becomes `file (restored).pdf`
- Undo also removes the empty folders the organizer created
- **Auto-sort mode:** `watch` sorts new downloads as they arrive, and waits for unfinished downloads (`.crdownload`, `.part`) to complete
- Skips hidden files, skips files that are open in another program (retries next time), and refuses to run on `/` or your home folder

## Quick start

Requires **Python 3.9+** and zero external packages. Clone or download this folder, then run:

```bash
# 1. Preview without moving anything
python organizer.py organize ~/Downloads --dry-run

# 2. Sort files (one folder per file type; add --date-folders to also group by month,
#    or --recursive to include subfolders)
python organizer.py organize ~/Downloads

# 3. See past runs
python organizer.py history ~/Downloads

# 4. Changed your mind? Reverse the latest run (or pick one with --run <id>)
python organizer.py undo ~/Downloads
```

Optional: install it as a global command (`file-organizer` or `organizer`):

```bash
pip install .
```

## Automatic sorting (no more re-running the command)

```bash
python organizer.py watch ~/Downloads
```

It sorts what's already there, then checks every few seconds and files new downloads on the spot. Press `Ctrl+C` (or close the window) to stop. Each batch is logged, so `undo` still works; use `python organizer.py undo ~/Downloads --all` to reverse everything.

### Windows: double-click buttons

Keep these three files next to `organizer.py`:

| File | What it does |
|------|--------------|
| `sort-now.bat` | One-click sort of your Downloads folder |
| `undo-last.bat` | Puts the last sort back |
| `auto-sort.bat` | Starts watching Downloads and sorts new files automatically |

To start auto-sort every time you log in: press `Win+R`, type `shell:startup`, and put a **shortcut** to `auto-sort.bat` in that folder (right-click the shortcut, Properties, Run: Minimized).

| Mode | Result |
|------|--------|
| `--by type` (default) | One folder per kind: `PDFs/`, `Apps/`, `Archives/` (WinRAR, ZIP, 7z), `Images/`, `Screenshots/`, `Videos/`, `Word Documents/`, ... `Other/` |
| `--by type --date-folders` | Same, but grouped by month inside each: `PDFs/2026-11/`, `Apps/2026-10/` |
| `--by date` | `2026/03/`, `2026/04/` ... |
| `--by ext` | `PDF/`, `PNG/`, `ZIP/` ... |

"Date" means when the file arrived: creation time on Windows, modified time on other systems.

Watch options: `--interval` (seconds between checks, default 5) and `--settle` (ignore files changed in the last N seconds, default 5).

History is stored in `<folder>/.organizer_history.json`.

## Tests

```bash
python test_organizer.py
```

## Customizing

Edit the `CATEGORIES` dict at the top of `organizer.py` to add your own file types or folders.

## License

MIT
