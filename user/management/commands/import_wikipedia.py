import json
import time
import urllib.parse
import urllib.request

from django.core.management.base import BaseCommand

from user.ingest import add_many

# Wikimedia asks every program to identify itself. Put your own email here.
USER_AGENT = "SearchLens-student-project/1.0 (educational project; contact: your-email@example.com)"
API = "https://en.wikipedia.org/w/api.php"

DEFAULT_TOPICS = [
    "Python programming language", "Machine learning", "Artificial intelligence", "Internet", "Cryptocurrency",
    "Climate change", "Solar energy", "Renewable energy", "Water cycle", "Photosynthesis", "DNA", "Vaccine",
    "COVID-19 pandemic", "Yoga", "Ayurveda", "Nutrition", "Black hole", "Space exploration", "Mathematics",
    "Chemistry", "India", "Hyderabad", "Mahatma Gandhi", "World War II", "Renaissance", "Economy of India",
    "Agriculture", "Cricket", "Association football", "Olympic Games", "Music", "Cinema of India", "Education",
    "Philosophy", "Psychology", "Medicine", "Cancer", "Electric vehicle", "Database", "Computer security",
]


def get_json(params):
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def find_titles(topic, n):
    data = get_json({"action": "query", "list": "search", "srsearch": topic, "srlimit": n, "format": "json"})
    return [h["title"] for h in data.get("query", {}).get("search", [])]


def fetch_article(title):
    data = get_json({"action": "query", "prop": "extracts", "explaintext": 1, "exsectionformat": "plain",
                     "titles": title, "redirects": 1, "format": "json"})
    pages = data.get("query", {}).get("pages", {})
    for p in pages.values():
        return p.get("title", title), p.get("extract", "")
    return title, ""


class Command(BaseCommand):
    help = ("Download Wikipedia articles about topics you choose.\n"
            "  python manage.py import_wikipedia                      (uses 40 built-in topics)\n"
            "  python manage.py import_wikipedia \"Hyderabad\" \"Cricket\" --per-topic 10")

    def add_arguments(self, parser):
        parser.add_argument("topics", nargs="*", help="topics to search for")
        parser.add_argument("--per-topic", type=int, default=8, help="articles per topic (default 8)")

    def handle(self, *args, **opts):
        topics = opts["topics"] or DEFAULT_TOPICS
        self.stdout.write("Fetching %d topic(s) x %d article(s). Please wait..." % (len(topics), opts["per_topic"]))
        counts = add_many(self.articles(topics, opts["per_topic"]), batch_size=50)
        self.stdout.write(self.style.SUCCESS(
            "Done. added %(added)d, duplicates skipped %(duplicate)d, too short %(empty)d" % counts))
        self.stdout.write("Text from Wikipedia is licensed CC BY-SA 4.0; each document keeps its source link.")

    def articles(self, topics, per_topic):
        for topic in topics:
            try:
                titles = find_titles(topic, per_topic)
            except Exception as e:
                self.stdout.write("  could not search '%s': %s" % (topic, e))
                continue
            got = 0
            for t in titles:
                try:
                    title, text = fetch_article(t)
                except Exception as e:
                    self.stdout.write("  skipped %s (%s)" % (t, e))
                    continue
                time.sleep(0.15)                                   # be polite to Wikipedia
                if len(text.split()) < 150:
                    continue
                got += 1
                yield {"title": title, "text": text, "category": topic, "source": "wikipedia",
                       "source_url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))}
            self.stdout.write("  %s: %d article(s)" % (topic, got))
