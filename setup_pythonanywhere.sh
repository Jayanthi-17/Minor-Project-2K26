#!/bin/bash
# SearchLens - one-time setup on PythonAnywhere.
# Run it from your project folder in a PythonAnywhere Bash console:   bash setup_pythonanywhere.sh
set -e
cd "$(dirname "$0")"
PROJECT_DIR="$(pwd)"
ME="${USER:-$(whoami)}"
DOMAIN="$(echo "$ME" | tr '[:upper:]' '[:lower:]').pythonanywhere.com"
VENV="$HOME/.virtualenvs/searchlens-env"

echo
echo "=== 1/6  Choosing Python ==="
PY=""
for v in 3.13 3.12 3.11 3.10; do
  if command -v "python$v" >/dev/null 2>&1; then PY="python$v"; break; fi
done
[ -n "$PY" ] || { echo "No Python 3.10-3.13 found. Tell Claude what 'ls /usr/bin/python3*' prints."; exit 1; }
echo "Using $PY"

echo
echo "=== 2/6  Checking that SQLite supports the search feature (FTS5) ==="
$PY -c "import sqlite3; c=sqlite3.connect(':memory:'); c.execute('create virtual table t using fts5(a)'); print('fts5 ok')" \
  || { echo "FTS5 is NOT available here. Stop and tell Claude."; exit 1; }

echo
echo "=== 3/6  Creating the virtualenv and installing packages (a few minutes) ==="
if [ ! -x "$VENV/bin/python" ]; then $PY -m venv "$VENV"; fi
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install -r requirements.txt
echo "Disk used by your account (limit on the free plan is about 512 MB):"
du -sh "$HOME" 2>/dev/null || true

echo
echo "=== 4/6  Preparing the database ==="
if [ ! -f db.sqlite3 ]; then
  echo "NOTE: db.sqlite3 was not found, so the site will start with an EMPTY library."
  echo "      Upload your db.sqlite3 and models/ folder (Files tab), then run this script again."
fi
"$VENV/bin/python" manage.py migrate
"$VENV/bin/python" manage.py collectstatic --noinput
"$VENV/bin/python" manage.py clearsessions
read -r -p "Delete ALL existing user/manager accounts (recommended for a public site)? [Y/n] " ANS
if [ "${ANS:-Y}" != "n" ] && [ "${ANS:-Y}" != "N" ]; then
  "$VENV/bin/python" manage.py shell -c "from user.models import userModel; from manager.models import managerModel; userModel.objects.all().delete(); managerModel.objects.all().delete(); print('accounts removed')"
fi

echo
echo "=== 5/6  Choose your admin login for the LIVE site ==="
read -r -p "Admin username: " ADMIN_USERNAME
while true; do
  read -r -s -p "Admin password (at least 10 characters): " ADMIN_PASSWORD; echo
  [ "${#ADMIN_PASSWORD}" -ge 10 ] && break
  echo "Too short, try again."
done

echo
echo "=== 6/6  Writing your WSGI settings ==="
export SL_PROJECT_DIR="$PROJECT_DIR" SL_DOMAIN="$DOMAIN" ADMIN_USERNAME ADMIN_PASSWORD
"$VENV/bin/python" - <<'PYEOF' > "$HOME/searchlens_wsgi.txt"
import os, secrets
r = repr
print("import os, sys")
print()
print("path = %s" % r(os.environ["SL_PROJECT_DIR"]))
print("if path not in sys.path:")
print("    sys.path.insert(0, path)")
print()
print("os.environ['DJANGO_SETTINGS_MODULE'] = 'searchengine.settings'")
print("os.environ['DEBUG'] = 'False'")
print("os.environ['SECRET_KEY'] = %s" % r(secrets.token_urlsafe(50)))
print("os.environ['ADMIN_USERNAME'] = %s" % r(os.environ["ADMIN_USERNAME"]))
print("os.environ['ADMIN_PASSWORD'] = %s" % r(os.environ["ADMIN_PASSWORD"]))
print("os.environ['ALLOWED_HOSTS'] = %s" % r(os.environ["SL_DOMAIN"]))
print("os.environ['CSRF_TRUSTED_ORIGINS'] = %s" % r("https://" + os.environ["SL_DOMAIN"]))
print()
print("from django.core.wsgi import get_wsgi_application")
print("application = get_wsgi_application()")
PYEOF
chmod 600 "$HOME/searchlens_wsgi.txt"

echo
echo "=============================================================="
echo " DONE. Now finish on the WEB tab of PythonAnywhere:"
echo "=============================================================="
echo " 1. Add a new web app > Manual configuration > $PY"
echo " 2. Source code:       $PROJECT_DIR"
echo "    Working directory: $PROJECT_DIR"
echo "    Virtualenv:        $VENV"
echo " 3. Static files:  URL  /static/   Directory  $PROJECT_DIR/staticfiles"
echo " 4. Click the WSGI file link, delete everything in it, and paste the contents of:"
echo "        $HOME/searchlens_wsgi.txt"
echo "    (show it with:   cat ~/searchlens_wsgi.txt   - keep it private)"
echo " 5. Click the green Reload button, then open  https://$DOMAIN"
echo