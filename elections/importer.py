"""Load the latest results from the india-lok-sabha-results databases.

https://github.com/sameerumralkar/india-lok-sabha-results restructures the
Election Commission of India's statistical reports as two SQLite files.
"""
import csv
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from difflib import SequenceMatcher
from pathlib import Path

from django.db import transaction

from .models import Candidate, Constituency, Election, Party, State
from .names import tidy_name, tidy_seat_name
from .states import state_slug

DATA_DIR = Path(__file__).parent / 'data'
# Assemblies last elected before this year no longer exist (Bombay, Madras, ...).
OLDEST_ASSEMBLY = 2021
PARTY_ALIASES = {'SHS (UBT)': 'SHSUBT'}


def import_parties():
    parties = [Party(**{key: value for key, value in row.items() if value})
               for row in read_csv('parties.csv')]
    Party.objects.bulk_create(
        parties, update_conflicts=True, unique_fields=['code'],
        update_fields=['short_name', 'name', 'color'])


class ResultsImporter:
    """Imports one kind of election. Running it again replaces the same election."""

    kind = seats_table = candidates_table = number = name = None

    def __init__(self, path):
        self.path = path
        self.parties = {party.code: party for party in Party.objects.all()}

    def run(self):
        with closing(sqlite3.connect(self.path)) as self.db:
            self.db.row_factory = sqlite3.Row
            for state, year in self.elections():
                yield self.import_election(state, year)

    def elections(self):
        """Yield (state name or None, year) for each election to import."""
        raise NotImplementedError

    @transaction.atomic
    def import_election(self, state_name, year):
        state = get_state(state_name) if state_name else None
        seats = self.rows(self.seats_table, state_name, year)
        Election.objects.filter(kind=self.kind, state=state, year=year).delete()
        election = Election.objects.create(
            kind=self.kind, state=state, year=year, source_url=seats[0]['source'] or '')

        previous = self.previous_winners(state_name, year)
        constituencies = {}
        for row in seats:
            key = row['state'], row['number']
            constituencies[key] = Constituency(
                election=election, state=get_state(row['state']), number=row['number'],
                name=tidy_seat_name(row['name']), reserved=row['reserved'] or 'GEN',
                electors=row['electors'], voters=row['voters'],
                previous_party=self.previous_party(previous.get(key), row['name']))
        candidates = defaultdict(list)
        for row in self.rows(self.candidates_table, state_name, year):
            key = row['state'], row['number']
            candidates[key].append(Candidate(
                constituency=constituencies[key], name='NOTA' if row['party'] == 'NOTA' else tidy_name(row['candidate']),
                party=self.party(row['party']), votes=row['votes'] or 0,
                postal_votes=row['postal'] or 0))
        self.add_uncontested(election, constituencies, candidates)
        self.save(constituencies, candidates)
        return election, len(constituencies), sum(map(len, candidates.values()))

    def rows(self, table, state, year, extra=''):
        query = (f'SELECT *, {self.number} AS number, {self.name} AS name FROM {table} '
                 f'WHERE year = ? AND (? IS NULL OR state = ?) {extra}')
        return self.db.execute(query, (year, state, state)).fetchall()

    def previous_winners(self, state, year):
        before, = self.db.execute(
            f'SELECT max(year) FROM {self.seats_table} WHERE year < ? AND (? IS NULL OR state = ?)',
            (year, state, state)).fetchone()
        return {(row['state'], row['number']): row
                for row in self.rows(self.candidates_table, state, before, 'AND won = 1')}

    def previous_party(self, winner, seat_name):
        """The last winner's party, unless the seat has since been redrawn or renumbered."""
        if winner and same_seat(winner['name'], seat_name):
            return self.party(winner['party'])
        return None

    def party(self, code):
        code = PARTY_ALIASES.get(code, code)
        if code not in self.parties:
            self.parties[code] = Party.objects.create(code=code, short_name=code, name=code)
        return self.parties[code]

    def add_uncontested(self, election, constituencies, candidates):
        """Add seats won unopposed that the source leaves out."""
        for row in read_csv('uncontested.csv'):
            key = row['state'], int(row['number'])
            if (election.kind == Election.Kind.ASSEMBLY and election.state.name == row['state']
                    and election.year == int(row['year']) and key not in constituencies):
                constituencies[key] = Constituency(
                    election=election, state=election.state, number=key[1],
                    name=row['name'], reserved=row['reserved'])
                candidates[key] = [Candidate(
                    constituency=constituencies[key], name=row['candidate'],
                    party=self.party(row['party']))]

    def save(self, constituencies, candidates):
        seats = list(constituencies.values())
        Constituency.objects.bulk_create(seats)
        Candidate.objects.bulk_create(
            [candidate for group in candidates.values() for candidate in group], batch_size=2000)
        for key, seat in constituencies.items():
            seat.set_result(candidates[key])
        Constituency.objects.bulk_update(seats, ['leader', 'runner_up', 'margin'], batch_size=200)


class AssemblyImporter(ResultsImporter):
    kind = Election.Kind.ASSEMBLY
    seats_table, candidates_table = 'ae_constituencies', 'ae_candidates'
    number, name = 'ac_no', 'ac_name'

    def elections(self):
        return self.db.execute(
            'SELECT state, max(year) FROM ae_constituencies GROUP BY state HAVING max(year) >= ?',
            (OLDEST_ASSEMBLY,)).fetchall()


class ParliamentImporter(ResultsImporter):
    kind = Election.Kind.PARLIAMENT
    seats_table, candidates_table = 'constituencies', 'candidates'
    # The source skips uncontested Surat (24), so it numbers the next two seats one too low.
    number = """CASE WHEN year = 2024 AND pc_name = 'Navsari' THEN 25
                     WHEN year = 2024 AND pc_name = 'Valsad' THEN 26 ELSE pc_no END"""
    name = 'pc_name'

    def elections(self):
        return [(None, *self.db.execute('SELECT max(year) FROM constituencies').fetchone())]


def get_state(name):
    return State.objects.get_or_create(slug=state_slug(name), defaults={'name': name})[0]


def same_seat(old_name, new_name):
    old, new = (re.sub(r'\W', '', tidy_seat_name(name).lower()) for name in (old_name, new_name))
    return SequenceMatcher(None, old, new).ratio() > 0.75


def read_csv(filename):
    with open(DATA_DIR / filename, encoding='utf-8', newline='') as file:
        return list(csv.DictReader(file))
