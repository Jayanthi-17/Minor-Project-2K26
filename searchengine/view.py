import hmac

from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from manager.models import managerModel
from user.auth_utils import (clear_failures, is_locked, register_failure,
                             role_required, start_session)
from user.models import userModel


def adminlogin(request):
    return render(request, "admin/adminlogin.html")


def adminloginentered(request):
    """The admin sign-in form posts here."""
    if request.method != 'POST':
        return redirect('adminhome')
    if is_locked(request, 'admin'):
        messages.error(request, 'Too many failed attempts. Please try again in 15 minutes.')
        return redirect('admin1')
    uname = (request.POST.get('uname') or '').encode()
    passwd = (request.POST.get('upasswd') or '').encode()
    right_name = hmac.compare_digest(uname, settings.ADMIN_USERNAME.encode())
    right_pass = hmac.compare_digest(passwd, settings.ADMIN_PASSWORD.encode())
    if right_name and right_pass and settings.ADMIN_USERNAME:
        clear_failures(request, 'admin')
        start_session(request, 'admin', 'Admin')
        return redirect('adminhome')
    register_failure(request, 'admin')
    messages.error(request, 'Invalid username or password.')
    return redirect('admin1')


@role_required('admin', 'admin1')
def adminhome(request):
    return render(request, "admin/adminloginentered.html")


@role_required('admin', 'admin1')
def userdetails(request):
    return render(request, "admin/userdetails.html", {"qs": userModel.objects.all().order_by('-id')})


@role_required('admin', 'admin1')
def managerdetails(request):
    return render(request, "admin/managerdetails.html", {"qs": managerModel.objects.all().order_by('-id')})


def _set_status(request, model, back):
    pid = request.POST.get('pid') or ''
    if pid.isdigit():
        status = 'Activated' if request.POST.get('action', 'activate') == 'activate' else 'Deactivated'
        model.objects.filter(id=int(pid)).update(status=status)
        messages.success(request, 'Account %s.' % status.lower())
    return redirect(back)


@role_required('admin', 'admin1')
@require_POST
def activateuser(request):
    return _set_status(request, userModel, 'userdetails')


@role_required('admin', 'admin1')
@require_POST
def activatemanager(request):
    return _set_status(request, managerModel, 'Managerdetails')
