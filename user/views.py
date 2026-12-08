import time

from django.contrib import messages
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render

from manager.models import *
from user import ltr
from user.auth_utils import (clear_failures, find_account, is_locked, register_failure,
                             role_required, start_session)
from user.forms import *
from user.models import *
from user.search_index import clean_query, run_search

PER_PAGE = 10


def site_stats():
    """numbers shown on the home page (zeros if the table is not created yet)"""
    try:
        agg = Document.objects.aggregate(words=Sum('word_count'))
        return {"doc_count": Document.objects.count(),
                "category_count": Document.objects.exclude(category="").values('category').distinct().count(),
                "word_total": agg['words'] or 0}
    except Exception:
        return {"doc_count": 0, "category_count": 0, "word_total": 0}


def index(request):
    return render(request, 'index.html', site_stats())


def logout(request):
    request.session.flush()                      # really signs you out
    return redirect('index')


# ------------------------------------------------------------------ user portal
def userlogin(request):
    return render(request, 'user/userlogin.html')


def userregister(request):
    if request.method == 'POST':
        form = userForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Account created. An admin must approve it before you can sign in.')
            return redirect('userlogin')
        for errors in form.errors.values():
            for e in errors:
                messages.error(request, e)
        return render(request, 'user/userregister.html', {'form': form})
    return render(request, 'user/userregister.html', {'form': userForm()})


def userlogincheck(request):
    if request.method != 'POST':
        return redirect('userlogin')
    if is_locked(request, 'user'):
        messages.error(request, 'Too many failed attempts. Please try again in 15 minutes.')
        return redirect('userlogin')
    account = find_account(userModel, request.POST.get('email'), request.POST.get('upasswd') or '')
    if account is None:
        register_failure(request, 'user')
        messages.error(request, 'Invalid email or password.')
        return redirect('userlogin')
    if account.status != 'Activated':
        messages.error(request, 'Your account is waiting for admin approval.')
        return redirect('userlogin')
    clear_failures(request, 'user')
    start_session(request, 'user', account.name, account.email)
    return redirect('userhome')


@role_required('user', 'userlogin')
def userhome(request):
    return render(request, 'user/userpage.html')


# ------------------------------------------------------------------ public search pages
def search(request):
    return render(request, 'user/search.html')


def pagerank(request):
    return render(request, 'user/search.html')


def search1(request):
    return render(request, 'user/search1.html')


def usersearchresult1(request):
    query = clean_query(request.GET.get('filename'))
    try:
        page = max(1, int(request.GET.get('page', 1)))
    except ValueError:
        page = 1
    rank = request.GET.get('rank') or 'ml'               # ML re-ranking is the default once a model is trained
    started = time.perf_counter()
    total, results, mode, meta = run_search(query, page, PER_PAGE, rank)
    elapsed_ms = round((time.perf_counter() - started) * 1000)
    pages = max(1, -(-total // PER_PAGE))              # round up
    return render(request, 'user/userdisplay.html', {
        "qs": results, "query": query, "total": total, "mode": mode,
        "page": page, "pages": pages, "has_prev": page > 1, "has_next": page < pages,
        "prev_page": page - 1, "next_page": page + 1, "elapsed_ms": elapsed_ms,
        "first": (page - 1) * PER_PAGE + 1 if total else 0, "last": min(page * PER_PAGE, total),
        "offset": (page - 1) * PER_PAGE,
        "indexed_count": Document.objects.count(),
        "rank_used": meta["rank_used"], "ml_ready": ltr.ml_available(),
        "capped": meta["capped"], "total_all": meta["total_all"], "candidates": ltr.CANDIDATES,
    })


def document(request, pk):
    doc = get_object_or_404(Document, pk=pk)
    return render(request, 'user/document.html', {"doc": doc, "query": clean_query(request.GET.get('q'))})


@role_required('admin', 'admin1')
def ranking_model(request):
    """Admin page: how well does the ML re-ranker do compared with plain BM25?"""
    m = ltr.load_metrics()
    context = {"m": m}
    if m:
        def row(name, a, b):
            gain = ((b - a) / a * 100) if a else 0.0
            return {"name": name, "bm25": round(a, 3), "ml": round(b, 3), "bm25_w": round(a * 100),
                    "ml_w": round(b * 100), "gain": round(gain, 1), "up": gain >= 0}
        context["rows"] = [row("NDCG@10", m["ndcg10_bm25"], m["ndcg10_ml"]),
                           row("Precision@10", m["p10_bm25"], m["p10_ml"]),
                           row("MRR", m["mrr_bm25"], m["mrr_ml"])]
        imp = sorted(m.get("importance", {}).items(), key=lambda kv: -kv[1])
        top = imp[0][1] if imp else 1
        context["importance"] = [{"name": ltr.LABELS.get(f, f), "pct": round(v / top * 100), "value": round(v * 100, 1)}
                                 for f, v in imp]
    return render(request, "admin/model.html", context)
