"""
Point your own copy of Animal Company at your YAACC server.

    python patch_url.py "<game folder>" https://your-name.pythonanywhere.com
    python patch_url.py "<game folder>" --restore

Works on a Steam install folder or an unpacked Quest APK. Every changed file is
backed up next to the original first. Needs Python 3.8+ and nothing else.
"""
import argparse
import mmap
import os
import shutil
import sys

ORIGINAL_URL = "https://animalcompany.us-east1.nakamacloud.io:443"
BACKUP = ".yaacc-backup"
ENCODINGS = ("utf-8", "utf-16-le")


def pad_url(url):
    """Pad with slashes: the game needs the new URL to be exactly as long."""
    url = url.strip().rstrip("/")
    if not url.startswith(("https://", "http://")) or not url.isascii() or " " in url:
        raise ValueError("The server URL must look like https://your-name.pythonanywhere.com")
    if len(url) > len(ORIGINAL_URL):
        raise ValueError(f"That URL is {len(url)} characters. The longest that fits is {len(ORIGINAL_URL)}.")
    return url.ljust(len(ORIGINAL_URL), "/")


def find_url(path):
    """Return [(offset, encoding)] for each copy of the original URL."""
    if os.path.getsize(path) == 0:
        return []
    hits = []
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for encoding in ENCODINGS:
            needle = ORIGINAL_URL.encode(encoding)
            at = data.find(needle)
            while at != -1:
                hits.append((at, encoding))
                at = data.find(needle, at + len(needle))
    return hits


def game_files(folder):
    for root, _, names in os.walk(folder):
        for name in names:
            path = os.path.join(root, name)
            if os.path.isfile(path) and not os.path.islink(path):
                yield path


def restore(folder):
    """Put backups back. Returns how many files were restored."""
    count = 0
    for backup in [p for p in game_files(folder) if p.endswith(BACKUP)]:
        path = backup[:-len(BACKUP)]
        if os.path.exists(path) and find_url(path):
            # Steam already replaced this file, so the backup is out of date.
            os.remove(backup)
        else:
            os.replace(backup, path)
            count += 1
    return count


def patch(folder, url):
    """Patch every file holding the URL. Returns the patched paths."""
    new_url = pad_url(url)
    restore(folder)  # so running it again with another URL works
    patched = []
    for path in list(game_files(folder)):
        if path.endswith((BACKUP, BACKUP + ".tmp")):
            continue
        hits = find_url(path)
        if not hits:
            continue
        shutil.copy2(path, path + BACKUP + ".tmp")
        os.replace(path + BACKUP + ".tmp", path + BACKUP)
        with open(path, "r+b") as f:
            for offset, encoding in hits:
                f.seek(offset)
                f.write(new_url.encode(encoding))
        patched.append(path)
    return patched


def main():
    parser = argparse.ArgumentParser(description="Point your copy of Animal Company at your YAACC server.")
    parser.add_argument("folder", help="the game's folder")
    parser.add_argument("url", nargs="?", help="your server URL")
    parser.add_argument("--restore", action="store_true", help="undo the patch")
    args = parser.parse_args()
    if not os.path.isdir(args.folder):
        sys.exit(f"Folder not found: {args.folder}")
    if not args.restore and not args.url:
        parser.error("give your server URL, or --restore to undo")
    try:
        if args.restore:
            print(f"Restored {restore(args.folder)} file(s).")
            return
        patched = patch(args.folder, args.url)
    except ValueError as e:
        sys.exit(str(e))
    except PermissionError as e:
        sys.exit(f"Can't write to {e.filename}. Close the game, and check you have permission to edit that folder.")
    if not patched:
        sys.exit("The server URL wasn't found, so nothing was patched. Check the folder is right. "
                 "If it is, this game version stores the URL differently and this script can't patch it.")
    for path in patched:
        print(f"Patched {path}")
    print("Done. Start the game to connect to your server.")


if __name__ == "__main__":
    main()
