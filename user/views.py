from builtins import Exception
import os
import time

from django.shortcuts import render, get_object_or_404
from django.http import HttpResponse
from django.contrib import messages
from django.conf import settings
from django.db.models import Sum

from user.forms import *
from user.models import *
from manager.models import *
from user.ranking import compute_weight, clean_query
from user.search_index import run_search
from user import ltr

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
    return render(request, "index.html")

def userlogin(request):
    return render(request,'user/userlogin.html')


def userregister(request):
    if request.method=='POST':
        form1=userForm(request.POST)
        if form1.is_valid():
            form1.save()
            print("succesfully saved the data")
            return render(request, "user/userlogin.html")
            #return HttpResponse("registreration succesfully completed")
        else:
            print("form not valied")
            return HttpResponse("form not valied")
    else:
        form=userForm()
        return render(request,"user/userregister.html",{"form":form})


def userlogincheck(request):
    if request.method == 'POST':
        sname = request.POST.get('email')
        print(sname)
        spasswd = request.POST.get('upasswd')
        print(spasswd)
        try:
            check = userModel.objects.get(email=sname,passwd=spasswd)
            # print('usid',usid,'pswd',pswd)
            print(check)
            # request.session['name'] = check.name
            # print("name",check.name)
            status = check.status
            print('status',status)
            if status == "Activated":
                request.session['email'] = check.email
                return render(request, 'user/userpage.html')
            else:
                messages.success(request, 'user is not activated')
                return render(request, 'user/userlogin.html')
        except Exception as e:
            print('Exception is ',str(e))
            pass
        messages.success(request,'Invalid name and password')
        return render(request,'user/userlogin.html')

def search(request):
    return render(request,'user/search.html')

def usersearchresult(request):
    filename = request.GET.get('filename')
    print("document type:",filename)
    check = uploadmodel.objects.filter(filename=filename)
    print(check)
    """for x in check:
        print(x.filename)
        print(x.filetype)
        print(x.id)"""
    object = check.filter(filename=filename)
    print("object:",object)
    return render(request, 'user/usersearchresult.html',{"object":object})

def weight(request):
    """The old 'Check' link: calculate the weight of one file and save it."""
    file = request.GET.get('file') or ''
    base = os.path.basename(file)
    path = os.path.join(settings.MEDIA_ROOT, 'files', 'pdfs', base)
    label_name = request.GET.get('filetype') or os.path.splitext(base)[0]
    s, rank, label = compute_weight(path)
    weightmodel.objects.update_or_create(
        file='files/pdfs/' + base,
        defaults={'filename': label_name, 'weight': s, 'rank': rank, 'label': label},
    )
    return render(request, "user/weight.html", {"dict": s})


def pagerank(request):
    return render(request, 'user/search.html')

def search1(request):
    return render(request,'user/search1.html')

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
