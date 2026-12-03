from django.db import migrations

from results.transliterate import WORD, to_english


def forwards(apps, schema_editor):
    """Rewrite names already imported in Malayalam, keeping the originals."""
    Candidate = apps.get_model('results', 'Candidate')
    Ward = apps.get_model('results', 'Ward')

    batch = []
    for c in Candidate.objects.only('id', 'name', 'name_ml'):
        if WORD.search(c.name):
            c.name_ml, c.name = c.name, to_english(c.name)
            batch.append(c)
    Candidate.objects.bulk_update(batch, ['name', 'name_ml'], batch_size=300)

    batch = []
    for w in Ward.objects.only('id', 'name', 'lead_candidate', 'lead_candidate_ml', 'runner_candidate'):
        if WORD.search(w.name + w.lead_candidate + w.runner_candidate):
            if WORD.search(w.lead_candidate):
                w.lead_candidate_ml, w.lead_candidate = w.lead_candidate, to_english(w.lead_candidate)
            w.name = to_english(w.name)
            w.runner_candidate = to_english(w.runner_candidate)
            batch.append(w)
    Ward.objects.bulk_update(
        batch, ['name', 'lead_candidate', 'lead_candidate_ml', 'runner_candidate'], batch_size=200)


class Migration(migrations.Migration):

    dependencies = [('results', '0003_english_names')]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
