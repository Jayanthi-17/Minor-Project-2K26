/* SearchLens UI - plain JavaScript, no libraries needed */
(function () {
  var root = document.documentElement;

  /* ---------- theme toggle (remembers choice) ---------- */
  try { var saved = localStorage.getItem('sl-theme'); if (saved) root.setAttribute('data-theme', saved); } catch (e) {}
  var themeBtn = document.getElementById('sl-theme');
  if (themeBtn) themeBtn.addEventListener('click', function () {
    var next = root.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
    root.setAttribute('data-theme', next);
    try { localStorage.setItem('sl-theme', next); } catch (e) {}
  });

  /* ---------- mobile menu ---------- */
  var burger = document.getElementById('sl-burger'), links = document.getElementById('sl-links');
  if (burger) burger.addEventListener('click', function () { links.classList.toggle('open'); });

  /* ---------- press "/" to focus the search box ---------- */
  var box = document.querySelector('.sl-search input[name="filename"]');
  document.addEventListener('keydown', function (e) {
    if (e.key === '/' && box && document.activeElement !== box) { e.preventDefault(); box.focus(); }
  });

  /* ---------- recent searches ---------- */
  function getRecent() { try { return JSON.parse(localStorage.getItem('sl-recent') || '[]'); } catch (e) { return []; } }
  function setRecent(a) { try { localStorage.setItem('sl-recent', JSON.stringify(a.slice(0, 6))); } catch (e) {} }
  var form = document.querySelector('.sl-search');
  if (form && box) form.addEventListener('submit', function () {
    var q = box.value.trim(); if (!q) return;
    var list = getRecent().filter(function (x) { return x.toLowerCase() !== q.toLowerCase(); });
    list.unshift(q); setRecent(list);
  });
  var recentBox = document.getElementById('sl-recent');
  if (recentBox) {
    var r = getRecent();
    if (r.length) {
      recentBox.innerHTML = '<small>Recent:</small>';
      r.forEach(function (q) {
        var a = document.createElement('a');
        a.className = 'sl-chip'; a.textContent = q;
        a.href = recentBox.getAttribute('data-url') + '?filename=' + encodeURIComponent(q);
        recentBox.appendChild(a);
      });
      var c = document.createElement('button');
      c.className = 'sl-clear'; c.textContent = 'clear';
      c.onclick = function () { setRecent([]); recentBox.innerHTML = ''; };
      recentBox.appendChild(c);
    }
  }

  /* ---------- background: slow-moving network of nodes (hints at the link graph) ---------- */
  var cv = document.getElementById('sl-bg');
  if (cv && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    var ctx = cv.getContext('2d'), W, H, pts = [], N = 46;
    function size() { W = cv.width = innerWidth; H = cv.height = innerHeight; }
    size(); addEventListener('resize', size);
    for (var i = 0; i < N; i++) pts.push({ x: Math.random() * innerWidth, y: Math.random() * innerHeight,
      vx: (Math.random() - .5) * .25, vy: (Math.random() - .5) * .25, r: 1.5 + Math.random() * 2 });
    (function loop() {
      ctx.clearRect(0, 0, W, H);
      var col = getComputedStyle(root).getPropertyValue('--accent').trim() || '#7c8cff';
      ctx.fillStyle = col; ctx.strokeStyle = col;
      pts.forEach(function (p) {
        p.x += p.vx; p.y += p.vy;
        if (p.x < 0 || p.x > W) p.vx *= -1; if (p.y < 0 || p.y > H) p.vy *= -1;
      });
      for (var a = 0; a < N; a++) {
        for (var b = a + 1; b < N; b++) {
          var dx = pts[a].x - pts[b].x, dy = pts[a].y - pts[b].y, d = Math.sqrt(dx * dx + dy * dy);
          if (d < 140) { ctx.globalAlpha = (1 - d / 140) * .22; ctx.beginPath(); ctx.moveTo(pts[a].x, pts[a].y); ctx.lineTo(pts[b].x, pts[b].y); ctx.stroke(); }
        }
        ctx.globalAlpha = .45; ctx.beginPath(); ctx.arc(pts[a].x, pts[a].y, pts[a].r, 0, 6.3); ctx.fill();
      }
      requestAnimationFrame(loop);
    })();
  }

  /* ---------- tilt effect on feature cards (small 3D touch) ---------- */
  document.querySelectorAll('.sl-feature').forEach(function (el) {
    el.addEventListener('mousemove', function (e) {
      var b = el.getBoundingClientRect(), x = (e.clientX - b.left) / b.width - .5, y = (e.clientY - b.top) / b.height - .5;
      el.style.transform = 'perspective(700px) rotateY(' + (x * 8) + 'deg) rotateX(' + (-y * 8) + 'deg)';
    });
    el.addEventListener('mouseleave', function () { el.style.transform = ''; });
  });

  /* ---------- results page ---------- */
  // fill the search box with what the user searched (read from the URL)
  var q = (new URLSearchParams(location.search).get('filename') || '').trim();
  if (box && q) box.value = q;

  var list = document.getElementById('sl-list');
  if (!list) return;

  var cards = Array.prototype.slice.call(list.querySelectorAll('.sl-card'));

  // 2) highlight the search words (text is escaped first, so file names can never inject HTML)
  var escHtml = function (t) { return t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); };
  var esc = function (t) { return t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); };
  var words = q.replace(/^\/+/, '').split(/\s+/).filter(Boolean).map(esc);
  var rx = words.length ? new RegExp('(' + words.join('|') + ')', 'ig') : null;
  function mark(el) { var t = escHtml(el.textContent); el.innerHTML = rx ? t.replace(rx, '<mark>$1</mark>') : t; }

  var scores = cards.map(function (c) { return parseFloat(c.dataset.score) || 0; });
  var maxS = Math.max.apply(null, scores.concat([1]));
  cards.forEach(function (c, i) {
    c.style.animationDelay = (i * 80) + 'ms';
    var sc = parseFloat(c.dataset.score) || 0, pct = Math.round(sc / maxS * 100);
    mark(c.querySelector('.sl-title a') || c.querySelector('.sl-title'));
    var sn = c.querySelector('.sl-snip'); if (sn && !sn.hasAttribute('data-hl')) mark(sn);
    setTimeout(function () { c.querySelector('.sl-bar i').style.width = pct + '%'; }, 120);
    c.querySelector('.sl-pct').textContent = pct + '%';
  });

  // 3) "Why this rank?" toggles
  list.addEventListener('click', function (e) {
    if (!e.target.classList.contains('sl-why')) return;
    var d = e.target.closest('.sl-card').querySelector('.sl-detail');
    d.classList.toggle('open');
    e.target.textContent = d.classList.contains('open') ? 'Hide explanation' : 'Why this rank?';
  });

  // 4) sorting + filtering (done in the browser, so it is instant)
  var mode = 'weight';
  function render() {
    var f = (document.getElementById('sl-filter').value || '').toLowerCase(), shown = 0;
    cards.sort(function (a, b) {
      return mode === 'name' ? a.dataset.name.localeCompare(b.dataset.name)
                             : ((parseFloat(b.dataset.score) || 0) - (parseFloat(a.dataset.score) || 0)) ||
                               ((parseFloat(b.dataset.weight) || 0) - (parseFloat(a.dataset.weight) || 0));
    });
    cards.forEach(function (c, i) {
      var ok = c.dataset.name.toLowerCase().indexOf(f) > -1;
      c.style.display = ok ? '' : 'none';
      if (ok) { shown++; c.querySelector('.sl-num').textContent = (parseInt(list.getAttribute('data-offset'), 10) || 0) + shown; }
      list.appendChild(c);
    });
    document.getElementById('sl-shown').textContent = shown;
  }
  document.querySelectorAll('.sl-tab').forEach(function (t) {
    t.addEventListener('click', function () {
      document.querySelectorAll('.sl-tab').forEach(function (x) { x.classList.remove('on'); });
      t.classList.add('on'); mode = t.dataset.sort; render();
    });
  });
  document.getElementById('sl-filter').addEventListener('input', render);
  render();
})();

/* ===== step 3: forms, upload, tables (separate block so it runs on every page) ===== */
(function () {
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  /* highlight the current page in the nav */
  $$('.sl-links a').forEach(function (a) {
    if (a.getAttribute('href') === location.pathname && location.pathname !== '/') a.classList.add('on');
  });

  /* placeholders for the Django-generated register fields */
  var ph = { id_name: 'Your full name', id_email: 'you@example.com', id_mobileno: '10-digit mobile number',
             id_passwd: 'Create a password', id_cwpasswd: 'Repeat the password' };
  Object.keys(ph).forEach(function (id) { var e = document.getElementById(id); if (e) e.placeholder = ph[id]; });

  /* only digits in the mobile field */
  var mob = document.getElementById('id_mobileno');
  if (mob) { mob.setAttribute('inputmode', 'numeric'); mob.addEventListener('input', function () { mob.value = mob.value.replace(/\D/g, '').slice(0, 10); }); }

  /* show / hide password buttons */
  $$('.sl-form input[type=password]').forEach(function (inp) {
    var wrap = document.createElement('div'); wrap.className = 'sl-pw';
    inp.parentNode.insertBefore(wrap, inp); wrap.appendChild(inp);
    var b = document.createElement('button'); b.type = 'button'; b.className = 'sl-eye'; b.title = 'Show / hide'; b.innerHTML = '&#128065;';
    b.onclick = function () { inp.type = inp.type === 'password' ? 'text' : 'password'; };
    wrap.appendChild(b);
  });

  /* password strength + match check */
  var pw = document.getElementById('id_passwd'), cw = document.getElementById('id_cwpasswd'), bar = $('#sl-strength i');
  if (pw && bar) {
    var label = $('#sl-strength-text'), match = $('#sl-match');
    pw.addEventListener('input', function () {
      var v = pw.value, n = 0;
      if (v.length >= 8) n++; if (/[A-Z]/.test(v) && /[a-z]/.test(v)) n++; if (/\d/.test(v)) n++; if (/[^A-Za-z0-9]/.test(v)) n++;
      var cols = ['#f87171', '#fbbf24', '#a3e635', '#34d399'], names = ['Weak', 'Fair', 'Good', 'Strong'];
      bar.style.width = v ? (n || 1) * 25 + '%' : '0'; bar.style.background = cols[Math.max(n - 1, 0)];
      label.textContent = v ? names[Math.max(n - 1, 0)] : ''; check();
    });
    function check() {
      if (!cw.value) { match.textContent = ''; cw.setCustomValidity(''); return; }
      var ok = pw.value === cw.value;
      match.textContent = ok ? 'Passwords match' : 'Passwords do not match';
      match.className = 'sl-match ' + (ok ? 'good' : 'bad');
      cw.setCustomValidity(ok ? '' : 'Passwords do not match');
    }
    cw.addEventListener('input', check);
  }

  /* upload drop zone: fills in name + type automatically */
  var file = document.getElementById('sl-file');
  if (file) {
    var drop = document.getElementById('sl-drop'), picked = document.getElementById('sl-picked');
    function show() {
      var fs = file.files, n = document.getElementById('sl-fname'), t = document.getElementById('sl-ftype');
      if (!fs.length) { picked.textContent = ''; return; }
      if (fs.length > 1) {
        picked.textContent = '\u2713 ' + fs.length + ' files selected';
        if (n) { n.value = ''; n.disabled = true; n.placeholder = 'Each file uses its own name'; }
        return;
      }
      var f = fs[0]; if (n) { n.disabled = false; n.placeholder = 'e.g. Corona report'; }
      var dot = f.name.lastIndexOf('.'), stem = dot > 0 ? f.name.slice(0, dot) : f.name, ext = dot > 0 ? f.name.slice(dot + 1) : '';
      var kb = f.size > 1048576 ? (f.size / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(f.size / 1024)) + ' KB';
      picked.textContent = '\u2713 ' + f.name + ' (' + kb + ')';
      if (n && !n.value) n.value = stem;
      if (t && !t.value) t.value = ext.toLowerCase();
    }
    file.addEventListener('change', show);
    ['dragenter', 'dragover'].forEach(function (ev) { drop.addEventListener(ev, function () { drop.classList.add('over'); }); });
    ['dragleave', 'drop'].forEach(function (ev) { drop.addEventListener(ev, function () { drop.classList.remove('over'); }); });
  }

  /* live table filter */
  $$('[data-filter-table]').forEach(function (inp) {
    inp.addEventListener('input', function () {
      var q = inp.value.toLowerCase();
      $$('#' + inp.getAttribute('data-filter-table') + ' tbody tr').forEach(function (r) {
        r.style.display = r.textContent.toLowerCase().indexOf(q) > -1 ? '' : 'none';
      });
    });
  });

  /* accuracy meter */
  $$('.sl-meter[data-value]').forEach(function (m, i) {
    setTimeout(function () { m.firstElementChild.style.width = Math.min(parseFloat(m.getAttribute('data-value')) || 0, 100) + '%'; }, 150 + i * 120);
  });

  /* "Uploading..." state on submit */
  $$('.sl-form').forEach(function (f) {
    f.addEventListener('submit', function () {
      var b = $('button[type=submit]', f); if (!b || !f.checkValidity()) return;
      setTimeout(function () { b.classList.add('loading'); b.textContent = 'Please wait...'; }, 0);
    });
  });
})();


/* ===== step 4: count-up numbers + highlighting inside the document viewer ===== */
(function () {
  var els = document.querySelectorAll('[data-countup]');
  Array.prototype.forEach.call(els, function (el) {
    var target = parseInt(el.getAttribute('data-countup'), 10) || 0, start = null, dur = 1100;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) { el.textContent = target.toLocaleString(); return; }
    function step(ts) {
      if (start === null) start = ts;
      var p = Math.min((ts - start) / dur, 1), e = 1 - Math.pow(1 - p, 3);
      el.textContent = Math.round(target * e).toLocaleString();
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  });

  var doc = document.getElementById('sl-doc');
  if (doc) {
    var q = (doc.getAttribute('data-q') || '').trim();
    var words = q.split(/\s+/).filter(Boolean).map(function (w) { return w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); });
    if (words.length) {
      var rx = new RegExp('(' + words.join('|') + ')', 'ig'), nodes = [], w = document.createTreeWalker(doc, NodeFilter.SHOW_TEXT);
      while (w.nextNode()) nodes.push(w.currentNode);
      var first = null;
      nodes.forEach(function (node) {
        if (!rx.test(node.nodeValue)) return;
        rx.lastIndex = 0;
        var frag = document.createDocumentFragment(), parts = node.nodeValue.split(rx);
        parts.forEach(function (part, i) {
          if (i % 2 === 1) { var m = document.createElement('mark'); m.textContent = part; frag.appendChild(m); if (!first) first = m; }
          else frag.appendChild(document.createTextNode(part));
        });
        node.parentNode.replaceChild(frag, node);
      });
      if (first) setTimeout(function () { first.scrollIntoView({ block: 'center', behavior: 'smooth' }); }, 300);
    }
  }
})();
