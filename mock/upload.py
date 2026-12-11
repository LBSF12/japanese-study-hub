"""Save an exam uploaded from the browser into the exams folder, in the layout discover() reads.

Uploaded files are untrusted, so: the user's file names are never used in paths, each file's first bytes must
match its type (a renamed .exe is refused), sizes are capped, nothing is overwritten, and files are written to a
temporary folder that is only renamed into place once everything has been saved.
"""
import re
import shutil
import uuid
from pathlib import Path

from django.conf import settings

from core.models import LEVEL_CODES

MB = 1024 * 1024
KINDS = {  # form field → (allowed types, saved name, max size, several files?)
    "paper": ({"pdf"}, "{stem}真题", 150 * MB, False),
    "audio": ({"mp3"}, "{stem}听力", None, False),  # limit from settings
    "answers": ({"pdf", "jpg", "png"}, "{stem}答案解析", 150 * MB, True),
    "scripts": ({"pdf"}, "{stem}听力原文", 150 * MB, True),
}
SPARE = 500 * MB  # keep this much disk free after saving


class UploadError(ValueError):
    pass


def sniff(head):
    """The real type from the first bytes, whatever the file name says."""
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "mp3"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    return None


def _limit(kind):
    return KINDS[kind][2] or settings.JSH_MAX_AUDIO_UPLOAD_BYTES


def target_folder(level, year, month, root=None):
    return Path(root or settings.EXAMS_DIR) / level / "uploaded" / f"{year}年{month:02d}月"


def save(level, year, month, files, root=None):
    """`files`: {kind: [UploadedFile, …]}. Returns the folder written. Raises UploadError with a readable reason."""
    from . import extract

    if level not in LEVEL_CODES:
        raise UploadError("Pick a level.")
    if not (2000 <= year <= 2100 and 1 <= month <= 12):
        raise UploadError("Pick the exam's year and month.")
    if not files.get("paper"):
        raise UploadError("The exam paper PDF is required.")
    slug = f"{level.lower()}-{year}-{month:02d}"
    if any(p.slug == slug for p in extract.discover(level, root)):
        raise UploadError(f"{level} {year}年{month}月 is already in the exams folder. Delete or rename that folder "
                          "first if you want to replace it.")
    plan, total = [], 0
    for kind, items in files.items():
        allowed, name, _max, several = KINDS[kind]
        items = [f for f in items if f]
        if len(items) > 1 and not several:
            raise UploadError(f"Only one {kind} file, please.")
        for i, f in enumerate(items[:10]):
            if f.size > _limit(kind):
                raise UploadError(f"{f.name} is too big ({f.size // MB} MB; limit {_limit(kind) // MB} MB).")
            f.seek(0)
            real = sniff(f.read(16))
            f.seek(0)
            if real not in allowed:
                raise UploadError(f"{f.name} is not a {' / '.join(sorted(allowed)).upper()} file.")
            stem = name.format(stem=f"{year}年{month:02d}月{level}")
            plan.append((f, f"{stem}{i + 1 if i else ''}.{real}"))
            total += f.size
    final = target_folder(level, year, month, root)
    if final.exists():
        raise UploadError(f"The folder {final.name} already exists under {level}/uploaded.")
    final.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(final.parent).free < total + SPARE:
        raise UploadError("Not enough free disk space for these files.")
    tmp = final.parent / f".uploading-{uuid.uuid4().hex[:8]}"
    tmp.mkdir()
    try:
        for f, filename in plan:
            assert re.fullmatch(r"[\w年月.]+", filename)  # built by us, never from the user's file name
            with open(tmp / filename, "wb") as out:
                for chunk in f.chunks():
                    out.write(chunk)
        tmp.rename(final)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return final
