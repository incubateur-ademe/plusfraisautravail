"""Tell Django that the category migrations it already ran have new numbers.

One-off, run before `migrate` (manage_jobs.sh): delete it once production
has been deployed with it.

The category migrations of sites-conformes are not merged upstream yet, and
upstream added migrations of its own in the meantime: the fork was rebased and
ours were renumbered after them. A database that ran them under their old
names would run them a second time, and fail on the tables that exist.
"""

from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder

# app: [(old number, new number, name)]
_SHIFTED = {
    "sites_conformes_core": [
        ("0087", "0089", "category"),
        ("0088", "0090", "rename_entries_per_page_catalogindexpage_posts_per_page"),
        ("0089", "0091", "contentpage_categories"),
        ("0090", "0092", "index_page_filter_categories"),
        ("0091", "0093", "category_tree"),
    ],
    "sites_conformes_blog": [
        ("0068", "0069", "move_category_table_to_core"),
        ("0069", "0070", "category_to_core_state"),
        ("0070", "0071", "rename_blog_categories_blogentrypage_categories"),
        ("0071", "0072", "index_page_filter_categories"),
    ],
    "sites_conformes_events": [
        ("0040", "0041", "category_to_core_state"),
        ("0041", "0042", "rename_event_categories_evententrypage_categories"),
        ("0042", "0043", "index_page_filter_categories"),
    ],
}
# app: {old name: new name}
RENUMBERED = {
    app: {f"{old}_{name}": f"{new}_{name}" for old, new, name in shifted}
    for app, shifted in _SHIFTED.items()
}


class Command(BaseCommand):
    help = "Rename the category migrations recorded under their old numbers."

    def handle(self, *args, **options):
        recorder = MigrationRecorder(connection)
        if not recorder.has_table():
            return  # new database: `migrate` runs everything under the new names
        with transaction.atomic():
            renamed = sum(
                recorder.migration_qs.filter(app=app, name=old).update(name=new)
                for app, names in RENUMBERED.items()
                for old, new in names.items()
            )
        self.stdout.write(f"{renamed} migration(s) renamed")

        # The upstream migrations now numbered below ours have not run, and
        # `migrate` refuses a history with such a hole. Each one runs here from
        # the state of its own place in the history: one of them alters the
        # blog Category model, which only exists before our migrations.
        # Rerunnable if it fails halfway.
        executor = MigrationExecutor(connection)
        graph, applied = executor.loader.graph, executor.loader.applied_migrations
        ours = [(app, new) for app, names in RENUMBERED.items() for new in names.values()]
        missing = dict.fromkeys(
            below
            for migration in ours
            if migration in applied
            for below in graph.forwards_plan(migration)
            if below not in applied
        )
        for key in missing:
            self.stdout.write(f"Applying {key[0]}.{key[1]}")
            state = executor.loader.project_state(key, at_end=False)
            executor.apply_migration(state, graph.nodes[key])
