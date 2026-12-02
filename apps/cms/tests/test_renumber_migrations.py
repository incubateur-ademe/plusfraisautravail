import pytest
from django.core.management import call_command
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder

from cms.pages.management.commands.renumber_migrations import RENUMBERED

pytestmark = pytest.mark.django_db


def test_migrations_recorded_under_their_old_numbers_take_the_new_ones():
    rows = MigrationRecorder(connection).migration_qs
    for app, names in RENUMBERED.items():
        for old, new in names.items():
            assert rows.filter(app=app, name=new).update(name=old) == 1, (app, new)

    call_command("renumber_migrations")

    for app, names in RENUMBERED.items():
        assert not rows.filter(app=app, name__in=names).exists()
        assert rows.filter(app=app, name__in=names.values()).count() == len(names)
    # A history `migrate` accepts, with nothing left to run.
    call_command("migrate", check_unapplied=True)
