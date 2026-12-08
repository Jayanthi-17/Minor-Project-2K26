"""
Learning-to-rank for SearchLens.

Pipeline:  BM25 finds the top 50 candidates  ->  XGBoost re-orders them using 10 features.
Training data is built automatically: each document category is a "topic", queries are made from the
words that best describe a topic, and a document is relevant when it belongs to that topic.
The model is evaluated on categories it never saw during training.
"""
import json
import math
import os
import random
import re
import time

FEATURES = ["bm25", "bm25_pos", "title_cov", "body_cov", "tf_log", "tf_density",
            "log_len", "first_pos", "title_len", "phrase"]

LABELS = {
    "bm25": "strong BM25 text match",
    "bm25_pos": "ranked high by BM25",
    "title_cov": "your words appear in the title",
    "body_cov": "it covers most of your words",
    "tf_log": "your words appear many times",
    "tf_density": "high concentration of your words",
    "log_len": "document length",
    "first_pos": "your words appear early in the text",
    "title_len": "title length",
    "phrase": "your exact phrase appears",
}

TEXT_LIMIT = 30000            # features only look at the first 30,000 characters (same in training and serving)
CANDIDATES = 50
JUNK_CATEGORIES = {"txt", "pdf", "docx", "md", "html", "htm", "csv", "pdfs", "files"}


# --------------------------------------------------------------------------- features
def features(tokens, title, text, word_count, bm25, pos):
    """One row of numbers describing how well a document fits a query. `pos` is the BM25 position (0 = best)."""
    n = len(tokens)
    if n == 0:
        return [0.0] * len(FEATURES)
    tl = (title or "").lower()
    xl = (text or "")[:TEXT_LIMIT].lower()
    counts = [xl.count(t) for t in tokens]
    tf = sum(counts)
    firsts = [xl.find(t) for t in tokens if t in xl]
    phrase = 0.0
    if n > 1:
        phrase = 1.0 if " ".join(tokens) in re.sub(r"\W+", " ", xl) else 0.0
    wc = max(int(word_count or 0), 1)
    return [
        float(bm25),
        1.0 / (pos + 1),
        sum(1 for t in tokens if t in tl) / n,
        sum(1 for c in counts if c) / n,
        math.log1p(tf),
        tf / wc,
        math.log1p(wc),
        (min(firsts) / max(len(xl), 1)) if firsts else 1.0,
        float(len((title or "").split())),
        phrase,
    ]


# --------------------------------------------------------------------------- metrics
def ndcg_at_k(rels, n_rel, k=10):
    dcg = sum(r / math.log2(i + 2) for i, r in enumerate(rels[:k]))
    ideal = sum(1.0 / math.log2(i + 2) for i in range(min(k, n_rel)))
    return dcg / ideal if ideal > 0 else 0.0


def precision_at_k(rels, k=10):
    return sum(rels[:k]) / float(k)


def reciprocal_rank(rels):
    for i, r in enumerate(rels):
        if r:
            return 1.0 / (i + 1)
    return 0.0


# --------------------------------------------------------------------------- model
def _train_model(X, y, groups):
    """XGBoost ranker (listwise, optimises NDCG). Falls back gracefully if a library is missing."""
    try:
        import xgboost as xgb
    except ImportError:
        xgb = None
    if xgb is not None:
        try:
            m = xgb.XGBRanker(objective="rank:ndcg", n_estimators=200, learning_rate=0.1, max_depth=4,
                              subsample=0.9, colsample_bytree=0.9, tree_method="hist", random_state=42)
            m.fit(X, y, group=groups)
            return m, "XGBRanker (rank:ndcg)"
        except Exception:
            m = xgb.XGBClassifier(n_estimators=200, learning_rate=0.1, max_depth=4, subsample=0.9,
                                  colsample_bytree=0.9, random_state=42, eval_metric="logloss")
            m.fit(X, y)
            return m, "XGBClassifier"
    from sklearn.ensemble import GradientBoostingClassifier
    m = GradientBoostingClassifier(n_estimators=120, max_depth=3, random_state=42)
    m.fit(X, y)
    return m, "GradientBoosting (xgboost not installed)"


def predict_scores(bundle, X):
    m = bundle["model"]
    if hasattr(m, "predict_proba"):
        return [float(v) for v in m.predict_proba(X)[:, 1]]
    return [float(v) for v in m.predict(X)]


def contributions(bundle, X):
    """Per-feature push on each document's score (SHAP values from XGBoost). None if unavailable."""
    if not bundle["type"].startswith("XGB"):
        return None
    try:
        import xgboost as xgb
        return bundle["model"].get_booster().predict(xgb.DMatrix(X), pred_contribs=True)
    except Exception:
        return None


def explain(row, top=3):
    pairs = sorted(zip(FEATURES, [float(v) for v in row[:len(FEATURES)]]), key=lambda p: -abs(p[1]))
    return [{"text": LABELS[f], "up": v > 0, "value": round(v, 2)} for f, v in pairs[:top] if abs(v) >= 0.01]


def rerank(tokens, cands, bundle):
    """cands = [{'title','text','word_count','bm25', ...}] in BM25 order.
    Returns a list in ML order: [{'cand','bm25_pos','ml_pos','ml_raw','explain'}]"""
    import numpy as np
    X = np.array([features(tokens, c["title"], c["text"], c["word_count"], c["bm25"], i)
                  for i, c in enumerate(cands)], dtype=float)
    scores = predict_scores(bundle, X)
    contribs = contributions(bundle, X)
    order = sorted(range(len(cands)), key=lambda i: -scores[i])
    out = []
    for new_pos, i in enumerate(order):
        out.append({"cand": cands[i], "bm25_pos": i + 1, "ml_pos": new_pos + 1, "ml_raw": scores[i],
                    "explain": explain(contribs[i]) if contribs is not None else []})
    return out


# --------------------------------------------------------------------------- storage
def model_dir():
    from django.conf import settings
    return os.path.join(getattr(settings, "DATA_DIR", settings.BASE_DIR), "models")


_CACHE = {"mtime": None, "bundle": None}


def load_bundle():
    path = os.path.join(model_dir(), "ranker.joblib")
    if not os.path.exists(path):
        return None
    mtime = os.path.getmtime(path)
    if _CACHE["mtime"] != mtime:
        import joblib
        _CACHE["bundle"] = joblib.load(path)
        _CACHE["mtime"] = mtime
    return _CACHE["bundle"]


def ml_available():
    try:
        return load_bundle() is not None
    except Exception:
        return False


def save_bundle(bundle, metrics):
    import joblib
    os.makedirs(model_dir(), exist_ok=True)
    joblib.dump(bundle, os.path.join(model_dir(), "ranker.joblib"))
    with open(os.path.join(model_dir(), "metrics.json"), "w") as f:
        json.dump(metrics, f, indent=2)
    _CACHE["mtime"] = None


def load_metrics():
    path = os.path.join(model_dir(), "metrics.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


# --------------------------------------------------------------------------- training
def make_queries(texts_by_cat, seed=42, per_cat_cap=11):
    """Make search queries from the words that best describe each category (TF-IDF across categories)."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    cats = sorted(texts_by_cat)
    vec = TfidfVectorizer(stop_words="english", sublinear_tf=True,
                          token_pattern=r"(?u)\b[a-zA-Z]{4,}\b")
    try:
        M = vec.fit_transform([texts_by_cat[c] for c in cats])
    except ValueError:
        raise ValueError("Could not find words that describe each category. Load more (and more varied) documents.")
    vocab = vec.get_feature_names_out()
    # a word is only a good topic word if few categories use it: weight = 1 - (categories using it / all categories)
    specific = 1.0 - M.getnnz(axis=0) / float(len(cats))
    rng = random.Random(seed)
    seen, queries = set(), []
    for ci, c in enumerate(cats):
        row = M[ci].toarray()[0] * specific
        top = [vocab[j] for j in row.argsort()[::-1][:30] if row[j] > 0]
        cand = [[t] for t in top[:5]]                                             # 5 single words
        for _ in range(4):
            if len(top) >= 10:
                cand.append(rng.sample(top[:10], 2))                              # 4 pairs
        for _ in range(2):
            if len(top) >= 15:
                cand.append(rng.sample(top[:15], 3))                              # 2 triples
        for words in cand[:per_cat_cap]:
            q = " ".join(words)
            if q not in seen:
                seen.add(q)
                queries.append((q, words, c))
    return queries


def _dataset(queries, get_candidates, n_rel_by_cat, need_relevant):
    rows, labels, groups, meta = [], [], [], []
    for q, toks, cat in queries:
        cands = get_candidates(q, toks)
        if not cands:
            continue
        rels = [1 if c["category"] == cat else 0 for c in cands]
        if need_relevant and not any(rels):
            continue
        for i, c in enumerate(cands):
            rows.append(features(toks, c["title"], c["text"], c["word_count"], c["bm25"], i))
        labels.extend(rels)
        groups.append(len(cands))
        meta.append((rels, n_rel_by_cat[cat]))
    return rows, labels, groups, meta


def _evaluate(model_bundle, rows, groups, meta):
    import numpy as np
    X = np.array(rows, dtype=float)
    scores = predict_scores(model_bundle, X) if model_bundle is not None else None
    res = {"bm25": [[], [], []], "ml": [[], [], []]}
    start = 0
    for size, (rels, n_rel) in zip(groups, meta):
        bm = rels
        res["bm25"][0].append(ndcg_at_k(bm, n_rel)); res["bm25"][1].append(precision_at_k(bm)); res["bm25"][2].append(reciprocal_rank(bm))
        if scores is not None:
            order = sorted(range(size), key=lambda i: -scores[start + i])
            ml = [rels[i] for i in order]
            res["ml"][0].append(ndcg_at_k(ml, n_rel)); res["ml"][1].append(precision_at_k(ml)); res["ml"][2].append(reciprocal_rank(ml))
        start += size
    mean = lambda v: sum(v) / len(v) if v else 0.0
    return {k: [mean(x) for x in v] for k, v in res.items()}


def run_training(texts_by_cat, n_rel_by_cat, get_candidates, seed=42, query_cap=400, log=print):
    """Returns (bundle, metrics). `get_candidates(query, tokens)` -> candidate dicts in BM25 order, each with
    id, title, text, word_count, category, bm25."""
    queries = make_queries(texts_by_cat, seed)
    rng = random.Random(seed)
    cats = sorted(texts_by_cat)
    if len(cats) < 4:
        raise ValueError("Need at least 4 categories with 15+ documents each. Load more data first.")
    rng.shuffle(cats)
    n_test = max(1, round(len(cats) * 0.3))
    test_cats = set(cats[:n_test])
    queries = [q for q in queries]
    rng.shuffle(queries)
    queries = queries[:query_cap]
    train_q = [q for q in queries if q[2] not in test_cats]
    test_q = [q for q in queries if q[2] in test_cats]
    log("queries: %d train (%d categories) / %d test (%d held-out categories)"
        % (len(train_q), len(cats) - n_test, len(test_q), n_test))

    log("collecting candidates for training queries...")
    Xr, y, g, _ = _dataset(train_q, get_candidates, n_rel_by_cat, need_relevant=True)
    if len(g) < 10:
        raise ValueError("Too few usable training queries (%d). Load more documents and try again." % len(g))
    log("collecting candidates for test queries...")
    Xt, yt, gt, meta_t = _dataset(test_q, get_candidates, n_rel_by_cat, need_relevant=False)

    import numpy as np
    log("training on %d rows..." % len(Xr))
    model, kind = _train_model(np.array(Xr, dtype=float), np.array(y), g)
    bundle = {"model": model, "type": kind, "features": FEATURES}
    ev = _evaluate(bundle, Xt, gt, meta_t) if gt else {"bm25": [0, 0, 0], "ml": [0, 0, 0]}

    log("retraining on all categories for the deployed model...")
    Xa, ya, ga, _ = _dataset(queries, get_candidates, n_rel_by_cat, need_relevant=True)
    final, kind = _train_model(np.array(Xa, dtype=float), np.array(ya), ga)
    bundle = {"model": final, "type": kind, "features": FEATURES}

    imp = {}
    if hasattr(final, "feature_importances_"):
        imp = {f: float(v) for f, v in zip(FEATURES, final.feature_importances_)}
    metrics = {
        "trained_at": time.strftime("%Y-%m-%d %H:%M"), "model_type": kind,
        "n_categories": len(cats), "n_test_categories": n_test,
        "n_train_queries": len(g), "n_test_queries": len(gt), "candidates": CANDIDATES,
        "ndcg10_bm25": ev["bm25"][0], "ndcg10_ml": ev["ml"][0],
        "p10_bm25": ev["bm25"][1], "p10_ml": ev["ml"][1],
        "mrr_bm25": ev["bm25"][2], "mrr_ml": ev["ml"][2],
        "importance": imp,
    }
    return bundle, metrics
