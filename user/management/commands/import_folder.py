import os

from django.core.management.base import BaseCommand, CommandError

from user.extract import SUPPORTED, extract_text
from user.ingest import add_many


class Command(BaseCommand):
    help = "Import every .txt .md .html .pdf .docx file inside a folder (and its sub-folders)."

    def add_arguments(self, parser):
        parser.add_argument("folder")

    def handle(self, *args, **opts):
        root = opts["folder"]
        if not os.path.isdir(root):
            raise CommandError("Folder not found: %s" % root)
        self.errors = 0
        counts = add_many(self.walk(root), batch_size=100)
        self.stdout.write(self.style.SUCCESS(
            "Done. added %(added)d, duplicates skipped %(duplicate)d, empty %(empty)d" % counts))
        if self.errors:
            self.stdout.write("%d file(s) could not be read (listed above)." % self.errors)

    def walk(self, root):
        for dirpath, _, names in os.walk(root):
            for name in sorted(names):
                if os.path.splitext(name)[1].lower() not in SUPPORTED:
                    continue
                path = os.path.join(dirpath, name)
                try:
                    text = extract_text(path)
                except Exception as e:
                    self.errors += 1
                    self.stdout.write("  skipped %s (%s)" % (name, e))
                    continue
                folder = os.path.basename(dirpath.rstrip("\\/")) or "files"
                yield {"title": os.path.splitext(name)[0], "text": text, "category": folder, "source": "folder"}
