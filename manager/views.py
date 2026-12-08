import os

from django.contrib import messages
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from manager.forms import *
from manager.models import *
from user.auth_utils import (clear_failures, find_account, is_locked, register_failure,
                             role_required, start_session)

MAX_UPLOAD_MB = 15


def managerlogin(request):
    return render(request, 'manager/managerlogin.html')


def managerregister(request):
    if request.method == 'POST':
        form = managerForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Account created. An admin must approve it before you can sign in.')
            return redirect('managerlogin')
        for errors in form.errors.values():
            for e in errors:
                messages.error(request, e)
        return render(request, 'manager/managerregister.html', {'form': form})
    return render(request, 'manager/managerregister.html', {'form': managerForm()})


def managerlogincheck(request):
    if request.method != 'POST':
        return redirect('managerlogin')
    if is_locked(request, 'manager'):
        messages.error(request, 'Too many failed attempts. Please try again in 15 minutes.')
        return redirect('managerlogin')
    account = find_account(managerModel, request.POST.get('email'), request.POST.get('upasswd') or '')
    if account is None:
        register_failure(request, 'manager')
        messages.error(request, 'Invalid email or password.')
        return redirect('managerlogin')
    if account.status != 'Activated':
        messages.error(request, 'Your account is waiting for admin approval.')
        return redirect('managerlogin')
    clear_failures(request, 'manager')
    start_session(request, 'manager', account.name, account.email)
    return redirect('managerhome')


@role_required('manager', 'managerlogin')
def managerhome(request):
    return render(request, 'manager/managerpage.html')


@role_required('manager', 'managerlogin')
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
            if f.size > MAX_UPLOAD_MB * 1024 * 1024:
                problems.append("%s: larger than %d MB" % (f.name, MAX_UPLOAD_MB))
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


@role_required('manager', 'managerlogin')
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


@role_required('manager', 'managerlogin')
@require_POST
def library_delete(request, pk):
    from user.models import Document
    from user.ingest import remove_document
    doc = get_object_or_404(Document, pk=pk)
    title = doc.title
    remove_document(doc)
    messages.success(request, 'Deleted "%s".' % title)
    return redirect('library')
