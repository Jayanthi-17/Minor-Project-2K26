from django.core.management.base import BaseCommand, CommandError

from user.ingest import add_many


class Command(BaseCommand):
    help = "Load a ready-made public dataset into the library.  Example: python manage.py import_dataset newsgroups"

    def add_arguments(self, parser):
        parser.add_argument("name", choices=["newsgroups"], help="dataset to load")
        parser.add_argument("--limit", type=int, default=0, help="only load this many documents (0 = all)")

    def handle(self, *args, **opts):
        if opts["name"] == "newsgroups":
            items = self.newsgroups(opts["limit"])
        self.stdout.write("Loading documents (the first time this can take a minute or two)...")
        counts = add_many(items, progress=lambda c: self.stdout.write("  added so far: %d" % c["added"]))
        self.stdout.write(self.style.SUCCESS(
            "Done. added %(added)d, duplicates skipped %(duplicate)d, too short %(empty)d" % counts))

    def newsgroups(self, limit):
        try:
            from sklearn.datasets import fetch_20newsgroups
        except ImportError:
            raise CommandError("scikit-learn is missing. Run: pip install scikit-learn")
        self.stdout.write("Downloading 20 Newsgroups (about 14 MB, only the first time)...")
        data = fetch_20newsgroups(subset="all", remove=("headers", "footers", "quotes"))
        n = 0
        for text, target in zip(data.data, data.target):
            if len(text.split()) < 40:                       # skip near-empty posts
                continue
            yield {"text": text, "category": data.target_names[target], "source": "newsgroups"}
            n += 1
            if limit and n >= limit:
                return
