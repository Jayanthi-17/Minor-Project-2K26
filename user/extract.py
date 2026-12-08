"""Turn an uploaded file into plain text. Supports .txt .md .csv .html .pdf .docx"""
import os
import re
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree

SUPPORTED = ('.txt', '.md', '.csv', '.html', '.htm', '.pdf', '.docx')


def clean_text(t):
    t = (t or "").replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t\f\v]+", " ", t)
    t = re.sub(r" ?\n ?", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _decode(data):
    for enc in ("utf-8", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1", errors="ignore")


class _Strip(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if tag in ("p", "br", "div", "li", "h1", "h2", "h3", "h4", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, d):
        if not self.skip:
            self.parts.append(d)


def _html(data):
    p = _Strip()
    p.feed(_decode(data))
    return "".join(p.parts)


def _docx(path):
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        root = ElementTree.fromstring(z.read("word/document.xml"))
    paras = []
    for p in root.iter(ns + "p"):
        paras.append("".join(t.text or "" for t in p.iter(ns + "t")))
    return "\n".join(paras)


def _pdf(path):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise RuntimeError("PDF support needs one extra package. Run:  pip install pypdf")
    reader = PdfReader(path)
    return "\n\n".join((page.extract_text() or "") for page in reader.pages)


def extract_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext not in SUPPORTED:
        raise ValueError("Unsupported file type '%s'. Use: %s" % (ext, ", ".join(SUPPORTED)))
    if ext == ".docx":
        text = _docx(path)
    elif ext == ".pdf":
        text = _pdf(path)
    else:
        with open(path, "rb") as f:
            data = f.read()
        text = _html(data) if ext in (".html", ".htm") else _decode(data)
    return clean_text(text)
