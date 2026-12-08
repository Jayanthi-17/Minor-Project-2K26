"""Shared login / security helpers for the User, Manager and Admin portals."""
from functools import wraps

from django import forms
from django.contrib import messages
from django.contrib.auth.hashers import check_password, identify_hasher, make_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.shortcuts import redirect

MAX_FAILURES = 5          # wrong passwords allowed ...
LOCK_SECONDS = 15 * 60    # ... per 15 minutes, per visitor


# ----------------------------------------------------------------------- passwords
def is_hashed(stored):
    try:
        identify_hasher(stored)
        return True
    except ValueError:
        return False


def verify_and_upgrade(account, raw):
    """True if `raw` is the account's password. Old plain-text accounts are converted to a hash on first login."""
    stored = account.passwd or ""
    if is_hashed(stored):
        return check_password(raw, stored)
    if stored and stored == raw:
        account.passwd = make_password(raw)
        account.cwpasswd = ""
        account.save(update_fields=["passwd", "cwpasswd"])
        return True
    return False


def find_account(model, email, raw):
    for acc in model.objects.filter(email__iexact=(email or "").strip()):
        if verify_and_upgrade(acc, raw):
            return acc
    return None


# ----------------------------------------------------------------------- brute-force protection
def _key(request, scope):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    ip = fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR", "?")
    return "login-fail:%s:%s" % (scope, ip)


def is_locked(request, scope):
    return cache.get(_key(request, scope), 0) >= MAX_FAILURES


def register_failure(request, scope):
    key = _key(request, scope)
    cache.set(key, cache.get(key, 0) + 1, LOCK_SECONDS)


def clear_failures(request, scope):
    cache.delete(_key(request, scope))


# ----------------------------------------------------------------------- sessions
def start_session(request, role, name, email=""):
    request.session.flush()                     # new session id on every login
    request.session["role"] = role
    request.session["name"] = name
    request.session["email"] = email


def role_required(role, login_name):
    """Only let a signed-in person with this role open the page; everyone else goes to the login page."""
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.session.get("role") != role:
                messages.error(request, "Please sign in to continue.")
                return redirect(login_name)
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


# ----------------------------------------------------------------------- registration forms
class AccountFormMixin:
    """Validation + safe saving for the User and Manager registration forms."""

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            raise forms.ValidationError("Enter a valid email address.")
        if self._meta.model.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_mobileno(self):
        mobile = (self.cleaned_data.get("mobileno") or "").strip()
        if not (mobile.isdigit() and len(mobile) == 10):
            raise forms.ValidationError("Mobile number must be exactly 10 digits.")
        return mobile

    def clean(self):
        data = super().clean()
        pw, confirm = data.get("passwd"), data.get("cwpasswd")
        if pw and len(pw) < 8:
            self.add_error("passwd", "Password must be at least 8 characters.")
        if pw and confirm and pw != confirm:
            self.add_error("cwpasswd", "Passwords do not match.")
        return data

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.passwd = make_password(self.cleaned_data["passwd"])
        obj.cwpasswd = ""                       # never store the confirmation copy
        obj.status = "waiting"                  # nobody can approve themselves by editing the form
        if commit:
            obj.save()
        return obj
