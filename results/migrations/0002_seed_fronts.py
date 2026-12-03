from django.db import migrations

from results.seed import ensure_fronts, ensure_parties


def seed(apps, schema_editor):
    Front = apps.get_model('results', 'Front')
    Party = apps.get_model('results', 'Party')
    Election = apps.get_model('results', 'Election')
    ensure_fronts(Front)
    ensure_parties(Party, Front)
    if not Election.objects.exists():
        Election.objects.create()


class Migration(migrations.Migration):

    dependencies = [
        ('results', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
