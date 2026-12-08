from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.models import Count

from user import ltr, search_index
from user.models import Document


class Command(BaseCommand):
    help = ("Train the XGBoost re-ranker and measure it against plain BM25 on categories it has not seen.\n"
            "Needs a library with at least 4 categories of 15+ documents (e.g. import_dataset newsgroups).")

    def add_arguments(self, parser):
        parser.add_argument("--queries", type=int, default=400, help="maximum number of training queries")

    def handle(self, *args, **opts):
        counts = (Document.objects.exclude(category="").values("category")
                  .annotate(n=Count("id")).filter(n__gte=15))
        n_rel = {c["category"]: c["n"] for c in counts if c["category"].lower() not in ltr.JUNK_CATEGORIES}
        if len(n_rel) < 4:
            raise CommandError("Only %d usable categories. Load more data first, e.g.:\n"
                               "  python manage.py import_dataset newsgroups" % len(n_rel))
        self.stdout.write("%d categories found. Preparing topic descriptions..." % len(n_rel))

        texts = {}
        for cat in n_rel:
            docs = Document.objects.filter(category=cat).order_by("id").values_list("text", flat=True)[:150]
            texts[cat] = " ".join(t[:3000] for t in docs)

        cur = connection.cursor()
        search_index.ensure_table(cur)

        def get_candidates(query, tokens):
            if not search_index.tokens(query):
                return []
            _, hits, _ = search_index.search(cur, query, ltr.CANDIDATES, 0)
            ids = [h["id"] for h in hits]
            docs = Document.objects.only("id", "title", "text", "category", "word_count").in_bulk(ids)
            return [{"id": h["id"], "title": docs[h["id"]].title, "text": docs[h["id"]].text,
                     "word_count": docs[h["id"]].word_count, "category": docs[h["id"]].category,
                     "bm25": h["score"]} for h in hits if h["id"] in docs]

        bundle, m = ltr.run_training(texts, n_rel, get_candidates, query_cap=opts["queries"],
                                     log=lambda s: self.stdout.write("  " + s))
        ltr.save_bundle(bundle, m)

        def line(name, a, b):
            gain = ((b - a) / a * 100) if a else 0
            return "  %-8s BM25 %.3f   ML %.3f   (%+.1f%%)" % (name, a, b, gain)
        self.stdout.write(self.style.SUCCESS("Model saved (%s). Results on held-out categories:" % m["model_type"]))
        self.stdout.write(line("NDCG@10", m["ndcg10_bm25"], m["ndcg10_ml"]))
        self.stdout.write(line("P@10", m["p10_bm25"], m["p10_ml"]))
        self.stdout.write(line("MRR", m["mrr_bm25"], m["mrr_ml"]))
        self.stdout.write("Open the Admin portal > Ranking model to see the charts.")
