from django.shortcuts import render
from manager.models import *
from manager.forms import *
from user.models import *
from django.http import HttpResponse
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.views.decorators.http import require_POST
import os
from builtins import Exception
from sklearn.model_selection import train_test_split
from sklearn.svm import SVC
from sklearn.metrics import classification_report, confusion_matrix
import pandas as pd
from django_pandas.io import read_frame



def managerlogin(request):
    return render(request,'manager/managerlogin.html')


def managerregister(request):
    if request.method=='POST':
        form1=managerForm(request.POST)
        if form1.is_valid():
            form1.save()
            print("succesfully saved the data")
            return render(request, 'manager/managerlogin.html')
            #return HttpResponse("registreration succesfully completed")
        else:
            print("form not valied")
            return HttpResponse("form not valied")
    else:
        form=managerForm()
        return render(request,"manager/managerregister.html",{"form":form})


def managerlogincheck(request):
    if request.method == 'POST':
        sname = request.POST.get('email')
        print(sname)
        spasswd = request.POST.get('upasswd')
        print(spasswd)
        try:
            check = managerModel.objects.get(email=sname,passwd=spasswd)
            # print('usid',usid,'pswd',pswd)
            print(check)
            # request.session['name'] = check.name
            # print("name",check.name)
            status = check.status
            print('status',status)
            if status == "Activated":
                request.session['email'] = check.email
                return render(request, 'manager/managerpage.html')
            else:
                messages.success(request, 'manager is not activated')
                return render(request, 'manager/managerlogin.html')
        except Exception as e:
            print('Exception is ',str(e))
            pass
        messages.success(request,'Invalid name and password')
        return render(request,'manager/managerlogin.html')



def fileupload(request):
    result = None
    if request.method == 'POST':
        from user.extract import extract_text, SUPPORTED
        from user.ingest import add_one
        files = request.FILES.getlist('file')
        title_in = (request.POST.get('filename') or '').strip()
        category = (request.POST.get('category') or '').strip()
        who = request.session.get('email', '')
        added, problems = 0, []
        last_doc = None
        for f in files:
            ext = os.path.splitext(f.name)[1].lower()
            if ext not in SUPPORTED:
                problems.append("%s: unsupported type" % f.name)
                continue
            stored = default_storage.save('files/pdfs/' + f.name, f)
            try:
                text = extract_text(default_storage.path(stored))
                title = title_in if (len(files) == 1 and title_in) else os.path.splitext(f.name)[0]
                status, doc = add_one({"title": title, "text": text, "category": category or ext.lstrip('.'),
                                       "source": "upload", "uploaded_by": who, "file": stored})
            except Exception as e:
                status, doc = "error", None
                problems.append("%s: %s" % (f.name, e))
            if status == "added":
                added += 1
                last_doc = doc
            else:
                default_storage.delete(stored)               # do not keep files that were not added
                if status == "duplicate":
                    problems.append("%s: already in the library" % f.name)
                elif status == "empty":
                    problems.append("%s: no readable text found" % f.name)
        if not files:
            problems.append("Please choose a file.")
        msg = ("%d document(s) added and searchable." % added) if added else "Nothing was added."
        if problems:
            msg += " " + " | ".join(problems)
        result = {"ok": added > 0, "message": msg, "doc_id": last_doc.id if (last_doc and added == 1) else None}
    return render(request, 'manager/uploadfile.html', {"result": result})


def library(request):
    from user.models import Document
    q = (request.GET.get('q') or '').strip()
    docs = Document.objects.all().order_by('-created')
    if q:
        docs = docs.filter(Q(title__icontains=q) | Q(category__icontains=q))
    page = Paginator(docs, 20).get_page(request.GET.get('page'))
    agg = Document.objects.aggregate(words=Sum('word_count'))
    context = {
        "page": page, "q": q, "doc_total": Document.objects.count(), "word_total": agg['words'] or 0,
        "categories": Document.objects.exclude(category="").values('category').annotate(n=Count('id')).order_by('-n')[:12],
    }
    context["category_total"] = Document.objects.exclude(category="").values('category').distinct().count()
    return render(request, 'manager/library.html', context)


@require_POST
def library_delete(request, pk):
    from user.models import Document
    from user.ingest import remove_document
    doc = get_object_or_404(Document, pk=pk)
    title = doc.title
    remove_document(doc)
    messages.success(request, 'Deleted "%s".' % title)
    return redirect('library')
