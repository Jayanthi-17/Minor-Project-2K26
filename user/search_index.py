"""
Full-text search using SQLite FTS5 (built into Python's sqlite3).
 - BM25 ranking (the same family of formula used by real search engines)
 - stemming ('virus' also finds 'viruses'), prefix match ('corona' finds 'coronavirus')
 - title words count 6x more than body words
The functions that take `cur` work with any sqlite cursor; run_search() is the Django entry point.
"""
import html
import re

TABLE = "doc_fts"
START, END = "\x02", "\x03"          # temporary highlight markers
TITLE_WEIGHT, BODY_WEIGHT = 6.0, 1.0
STOP = set("a an the is are was were be of in on at to for and or not with what which who how why when where do does did "
           "i you it this that these those as by from about".split())


def _sql(cur, sql):
    """Django cursors need %s placeholders; a plain sqlite3 cursor needs ?  (no other % is used in our SQL)"""
    if type(cur).__module__.startswith("django"):
        return sql.replace("?", "%s")
    return sql


def ensure_table(cur):
    cur.execute("CREATE VIRTUAL TABLE IF NOT EXISTS %s USING fts5(title, body, tokenize='porter unicode61')" % TABLE)


def add_rows(cur, rows):
    """rows = [(doc_id, title, body), ...]  (the FTS rowid is the document id)"""
    cur.executemany(_sql(cur, "INSERT INTO %s(rowid, title, body) VALUES (?, ?, ?)" % TABLE), rows)


def remove_row(cur, doc_id):
    cur.execute(_sql(cur, "DELETE FROM %s WHERE rowid = ?" % TABLE), [doc_id])


def drop_table(cur):
    cur.execute("DROP TABLE IF EXISTS %s" % TABLE)


def count_rows(cur):
    cur.execute("SELECT count(*) FROM %s" % TABLE)
    return cur.fetchone()[0]


def tokens(query):
    toks = re.findall(r"\w+", (query or "").lower())
    keep = [t for t in toks if t not in STOP] or toks      # ignore 'the', 'is'... unless that is all there is
    seen, out = set(), []
    for t in keep:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out[:10]


def make_match(toks, mode="AND"):
    parts = ['"%s"*' % t if len(t) >= 3 else '"%s"' % t for t in toks]
    return (" OR " if mode == "OR" else " ").join(parts)


def _markup(snippet):
    """escape everything, then turn our markers into <mark> (safe to print with |safe)"""
    return html.escape(snippet).replace(START, "<mark>").replace(END, "</mark>")


def search(cur, query, limit=10, offset=0):
    """returns (total, hits, mode)  hits = [{'id','score','snippet'}]"""
    toks = tokens(query)
    if not toks:
        return 0, [], "AND"
    mode, match, total = "AND", make_match(toks, "AND"), 0
    for mode in ("AND", "OR"):                                 # all words first, then any word
        match = make_match(toks, mode)
        cur.execute(_sql(cur, "SELECT count(*) FROM %s WHERE %s MATCH ?" % (TABLE, TABLE)), [match])
        total = cur.fetchone()[0]
        if total or len(toks) == 1:
            break
    if not total:
        return 0, [], mode
    cur.execute(
        _sql(cur, "SELECT rowid, bm25(%s, ?, ?) AS score, snippet(%s, 1, ?, ?, ?, 30) FROM %s "
                  "WHERE %s MATCH ? ORDER BY score LIMIT ? OFFSET ?" % (TABLE, TABLE, TABLE, TABLE)),
        [TITLE_WEIGHT, BODY_WEIGHT, START, END, "\u2026", match, limit, offset])
    hits = [{"id": r[0], "score": -r[1], "snippet": _markup(r[2] or "")} for r in cur.fetchall()]
    return total, hits, mode


# ---------------------------------------------------------------- Django entry points
def _plain(d, hit):
    return {
        "id": d.id, "filename": d.title, "category": d.category, "source": d.source,
        "word_count": d.word_count, "file": d.file.name if d.file else "",
        "bm25": round(hit["score"], 3), "score": round(hit["score"], 3), "snippet": hit["snippet"],
        "weight": d.word_count, "moved": 0, "moved_abs": 0, "explain": [], "bm25_pos": 0, "ml_pos": 0,
    }


def run_search(query, page=1, per_page=10, rank="bm25"):
    """returns (total, results, mode, meta).  rank = 'bm25' or 'ml' (XGBoost re-ranking of the top 50)."""
    from django.db import connection
    from user.models import Document
    from user import ltr
    cur = connection.cursor()
    ensure_table(cur)
    meta = {"rank_used": "bm25", "model_missing": False, "capped": False, "total_all": 0}

    bundle = ltr.load_bundle() if rank == "ml" else None
    if rank == "ml" and bundle is None:
        meta["model_missing"] = True

    if bundle is None:                                        # plain BM25, paged straight from the index
        total, hits, mode = search(cur, query, per_page, (page - 1) * per_page)
        docs = Document.objects.in_bulk([h["id"] for h in hits])
        out = [_plain(docs[h["id"]], h) for h in hits if h["id"] in docs]
        meta["total_all"] = total
        return total, out, mode, meta

    # ML mode: take the top candidates by BM25, then let the model re-order them
    total_all, hits, mode = search(cur, query, ltr.CANDIDATES, 0)
    docs = Document.objects.in_bulk([h["id"] for h in hits])
    hits = [h for h in hits if h["id"] in docs]
    cands = []
    for h in hits:
        d = docs[h["id"]]
        cands.append({"doc": d, "hit": h, "title": d.title, "text": d.text,
                      "word_count": d.word_count, "bm25": h["score"]})
    meta.update(rank_used="ml", total_all=total_all, capped=total_all > len(cands))
    ranked = ltr.rerank(tokens(query), cands, bundle) if cands else []
    raw = [r["ml_raw"] for r in ranked]
    lo, hi = (min(raw), max(raw)) if raw else (0, 0)
    out = []
    for r in ranked:
        item = _plain(r["cand"]["doc"], r["cand"]["hit"])
        item["score"] = round((r["ml_raw"] - lo) / (hi - lo + 1e-9) * 100, 2)
        item["bm25_pos"], item["ml_pos"] = r["bm25_pos"], r["ml_pos"]
        item["moved"] = r["bm25_pos"] - r["ml_pos"]
        item["moved_abs"] = abs(item["moved"])
        item["explain"] = r["explain"]
        out.append(item)
    start = (page - 1) * per_page
    return len(out), out[start:start + per_page], mode, meta
"""
Full-text search using SQLite FTS5 (built into Python's sqlite3).
 - BM25 ranking (the same family of formula used by real search engines)
 - stemming ('virus' also finds 'viruses'), prefix match ('corona' finds 'coronavirus')
 - title words count 6x more than body words
The functions that take `cur` work with any sqlite cursor; run_search() is the Django entry point.
"""
import html
import re

TABLE = "doc_fts"
START, END = "\x02", "\x03"          # temporary highlight markers
TITLE_WEIGHT, BODY_WEIGHT = 6.0, 1.0
STOP = set("a an the is are was were be of in on at to for and or not with what which who how why when where do does did "
           "i you it this that these those as by from about".split())


def _sql(cur, sql):
    """Django cursors need %s placeholders; a plain sqlite3 cursor needs ?  (no other % is used in our SQL)"""
    if type(cur).__module__.startswith("django"):
        return sql.replace("?", "%s")
    return sql


def ensure_table(cur):
    cur.execute("CREATE VIRTUAL TABLE IF NOT EXISTS %s USING fts5(title, body, tokenize='porter unicode61')" % TABLE)


def add_rows(cur, rows):
    """rows = [(doc_id, title, body), ...]  (the FTS rowid is the document id)"""
    cur.executemany(_sql(cur, "INSERT INTO %s(rowid, title, body) VALUES (?, ?, ?)" % TABLE), rows)


def remove_row(cur, doc_id):
    cur.execute(_sql(cur, "DELETE FROM %s WHERE rowid = ?" % TABLE), [doc_id])


def drop_table(cur):
    cur.execute("DROP TABLE IF EXISTS %s" % TABLE)


def count_rows(cur):
    cur.execute("SELECT count(*) FROM %s" % TABLE)
    return cur.fetchone()[0]


def tokens(query):
    toks = re.findall(r"\w+", (query or "").lower())
    keep = [t for t in toks if t not in STOP] or toks      # ignore 'the', 'is'... unless that is all there is
    seen, out = set(), []
    for t in keep:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out[:10]


def make_match(toks, mode="AND"):
    parts = ['"%s"*' % t if len(t) >= 3 else '"%s"' % t for t in toks]
    return (" OR " if mode == "OR" else " ").join(parts)


def _markup(snippet):
    """escape everything, then turn our markers into <mark> (safe to print with |safe)"""
    return html.escape(snippet).replace(START, "<mark>").replace(END, "</mark>")


def search(cur, query, limit=10, offset=0):
    """returns (total, hits, mode)  hits = [{'id','score','snippet'}]"""
    toks = tokens(query)
    if not toks:
        return 0, [], "AND"
    mode, match, total = "AND", make_match(toks, "AND"), 0
    for mode in ("AND", "OR"):                                 # all words first, then any word
        match = make_match(toks, mode)
        cur.execute(_sql(cur, "SELECT count(*) FROM %s WHERE %s MATCH ?" % (TABLE, TABLE)), [match])
        total = cur.fetchone()[0]
        if total or len(toks) == 1:
            break
    if not total:
        return 0, [], mode
    cur.execute(
        _sql(cur, "SELECT rowid, bm25(%s, ?, ?) AS score, snippet(%s, 1, ?, ?, ?, 30) FROM %s "
                  "WHERE %s MATCH ? ORDER BY score LIMIT ? OFFSET ?" % (TABLE, TABLE, TABLE, TABLE)),
        [TITLE_WEIGHT, BODY_WEIGHT, START, END, "\u2026", match, limit, offset])
    hits = [{"id": r[0], "score": -r[1], "snippet": _markup(r[2] or "")} for r in cur.fetchall()]
    return total, hits, mode


# ---------------------------------------------------------------- Django entry points
def _plain(d, hit):
    return {
        "id": d.id, "filename": d.title, "category": d.category, "source": d.source,
        "word_count": d.word_count, "file": d.file.name if d.file else "",
        "bm25": round(hit["score"], 3), "score": round(hit["score"], 3), "snippet": hit["snippet"],
        "weight": d.word_count, "moved": 0, "moved_abs": 0, "explain": [], "bm25_pos": 0, "ml_pos": 0,
    }


def run_search(query, page=1, per_page=10, rank="bm25"):
    """returns (total, results, mode, meta).  rank = 'bm25' or 'ml' (XGBoost re-ranking of the top 50)."""
    from django.db import connection
    from user.models import Document
    from user import ltr
    cur = connection.cursor()
    ensure_table(cur)
    meta = {"rank_used": "bm25", "model_missing": False, "capped": False, "total_all": 0}

    bundle = ltr.load_bundle() if rank == "ml" else None
    if rank == "ml" and bundle is None:
        meta["model_missing"] = True

    if bundle is None:                                        # plain BM25, paged straight from the index
        total, hits, mode = search(cur, query, per_page, (page - 1) * per_page)
        docs = Document.objects.in_bulk([h["id"] for h in hits])
        out = [_plain(docs[h["id"]], h) for h in hits if h["id"] in docs]
        meta["total_all"] = total
        return total, out, mode, meta

    # ML mode: take the top candidates by BM25, then let the model re-order them
    total_all, hits, mode = search(cur, query, ltr.CANDIDATES, 0)
    docs = Document.objects.in_bulk([h["id"] for h in hits])
    hits = [h for h in hits if h["id"] in docs]
    cands = []
    for h in hits:
        d = docs[h["id"]]
        cands.append({"doc": d, "hit": h, "title": d.title, "text": d.text,
                      "word_count": d.word_count, "bm25": h["score"]})
    meta.update(rank_used="ml", total_all=total_all, capped=total_all > len(cands))
    ranked = ltr.rerank(tokens(query), cands, bundle) if cands else []
    raw = [r["ml_raw"] for r in ranked]
    lo, hi = (min(raw), max(raw)) if raw else (0, 0)
    out = []
    for r in ranked:
        item = _plain(r["cand"]["doc"], r["cand"]["hit"])
        item["score"] = round((r["ml_raw"] - lo) / (hi - lo + 1e-9) * 100, 2)
        item["bm25_pos"], item["ml_pos"] = r["bm25_pos"], r["ml_pos"]
        item["moved"] = r["bm25_pos"] - r["ml_pos"]
        item["moved_abs"] = abs(item["moved"])
        item["explain"] = r["explain"]
        out.append(item)
    start = (page - 1) * per_page
    return len(out), out[start:start + per_page], mode, meta
