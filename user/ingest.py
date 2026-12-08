"""Put documents into the database + the search index. Used by uploads and by the import commands."""
import hashlib

from django.db import connection, transaction

from user import search_index
from user.extract import clean_text
from user.models import Document

MAX_CHARS = 400000


def _hash(text):
    return hashlib.sha1(" ".join(text.lower().split()).encode("utf-8", "ignore")).hexdigest()


def prepare(item):
    """item = dict(title, text, category, source, source_url, uploaded_by, file). Returns clean dict or None."""
    text = clean_text(item.get("text", ""))[:MAX_CHARS]
    words = len(text.split())
    if words < 3:
        return None
    title = (item.get("title") or "").strip()
    if not title:
        first = next((ln for ln in text.split("\n") if ln.strip()), "Untitled")
        title = first.strip()
    return {
        "title": title[:255], "text": text, "word_count": words, "content_hash": _hash(text),
        "category": (item.get("category") or "")[:100], "source": (item.get("source") or "upload")[:30],
        "source_url": (item.get("source_url") or "")[:500], "uploaded_by": (item.get("uploaded_by") or "")[:100],
        "file": item.get("file") or "",
    }


def add_one(item):
    """returns (status, document)  status = 'added' | 'duplicate' | 'empty'"""
    p = prepare(item)
    if p is None:
        return "empty", None
    old = Document.objects.filter(content_hash=p["content_hash"]).first()
    if old is not None:
        return "duplicate", old
    with transaction.atomic():
        doc = Document.objects.create(**p)
        cur = connection.cursor()
        search_index.ensure_table(cur)
        search_index.add_rows(cur, [(doc.id, doc.title, doc.text)])
    return "added", doc


def _flush(batch, counts):
    existing = set(Document.objects.filter(content_hash__in=[p["content_hash"] for p in batch])
                   .values_list("content_hash", flat=True))
    seen, rows = set(), []
    with transaction.atomic():
        for p in batch:
            h = p["content_hash"]
            if h in existing or h in seen:
                counts["duplicate"] += 1
                continue
            seen.add(h)
            doc = Document.objects.create(**p)
            rows.append((doc.id, doc.title, doc.text))
            counts["added"] += 1
        if rows:
            cur = connection.cursor()
            search_index.ensure_table(cur)
            search_index.add_rows(cur, rows)


def add_many(items, batch_size=500, progress=None):
    """Bulk import. `items` can be any iterable of dicts. Returns counts."""
    counts = {"added": 0, "duplicate": 0, "empty": 0}
    batch = []
    for it in items:
        p = prepare(it)
        if p is None:
            counts["empty"] += 1
            continue
        batch.append(p)
        if len(batch) >= batch_size:
            _flush(batch, counts)
            batch = []
            if progress:
                progress(counts)
    if batch:
        _flush(batch, counts)
        if progress:
            progress(counts)
    return counts


def remove_document(doc):
    cur = connection.cursor()
    search_index.ensure_table(cur)
    search_index.remove_row(cur, doc.id)
    if doc.file:
        doc.file.delete(save=False)
    doc.delete()
