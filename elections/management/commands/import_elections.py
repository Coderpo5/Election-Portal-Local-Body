import gzip
import shutil
import tempfile
from pathlib import Path

import requests
from django.core.management.base import BaseCommand

from elections.importer import AssemblyImporter, ParliamentImporter, import_parties

SOURCE = 'https://raw.githubusercontent.com/sameerumralkar/india-lok-sabha-results/HEAD/data/'
FILES = {'lok_sabha.db': ParliamentImporter, 'state_assemblies.db': AssemblyImporter}
COMPRESSED = {'state_assemblies.db'}


class Command(BaseCommand):
    help = 'Import the latest parliament election and the latest assembly election of every state.'

    def add_arguments(self, parser):
        parser.add_argument('--dir', type=Path, help='Folder to keep the downloads in and reuse.')

    def handle(self, *args, **options):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            folder = options['dir'] or Path(temporary)
            folder.mkdir(parents=True, exist_ok=True)
            import_parties()
            for filename, importer in FILES.items():
                path = folder / filename
                if not path.exists():
                    self.download(filename, path)
                for election, seats, candidates in importer(path).run():
                    self.stdout.write(f'{election}: {seats} seats, {candidates} candidates')

    def download(self, filename, path):
        compressed = filename in COMPRESSED
        self.stdout.write(f'Downloading {filename}...')
        partial = path.with_suffix('.part')
        with requests.get(SOURCE + filename + ('.gz' if compressed else ''),
                          headers={'Accept-Encoding': 'identity'}, stream=True, timeout=60) as response:
            response.raise_for_status()
            content = gzip.GzipFile(fileobj=response.raw) if compressed else response.raw
            with open(partial, 'wb') as file:
                shutil.copyfileobj(content, file)
        partial.replace(path)
