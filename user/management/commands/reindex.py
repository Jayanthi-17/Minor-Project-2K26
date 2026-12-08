from django.core.management.base import BaseCommand
from django.db import connection

from user import search_index
from user.models import Document


class Command(BaseCommand):
    help = "Rebuild the search index from the documents table (use if search results look wrong)."

    def handle(self, *args, **opts):
        cur = connection.cursor()
        search_index.drop_table(cur)
        search_index.ensure_table(cur)
        rows, total = [], 0
        for d in Document.objects.all().iterator():
            rows.append((d.id, d.title, d.text))
            if len(rows) >= 500:
                search_index.add_rows(cur, rows)
                total += len(rows)
                rows = []
        if rows:
            search_index.add_rows(cur, rows)
            total += len(rows)
        self.stdout.write(self.style.SUCCESS("Search index rebuilt: %d document(s)." % total))
