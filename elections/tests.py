import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from .commons_maps import read_seats
from .importer import AssemblyImporter, ParliamentImporter, import_parties
from .maps import render_svg
from .models import Candidate, Constituency, Election, Party, State
from .names import tidy_name, tidy_seat_name
from .templatetags.numbers import indian


class FormattingTests(SimpleTestCase):
    def test_names(self):
        self.assertEqual(tidy_name('M.K.  STALIN'), 'M.K. Stalin')
        self.assertEqual(tidy_name('S.vijayakumar'), 'S.Vijayakumar')
        self.assertEqual(tidy_name("CATHERINE O'SULLIVAN"), "Catherine O'Sullivan")
        self.assertEqual(tidy_seat_name('DIMAPUR-II (ST)'), 'Dimapur-II')
        self.assertEqual(tidy_seat_name('RAMNAGAR(SC) (SC)'), 'Ramnagar')

    def test_indian_numbers(self):
        for value, text in [(0, '0'), (999, '999'), (1000, '1,000'), (1234567, '12,34,567'), (None, '-')]:
            self.assertEqual(indian(value), text)


class MapTests(SimpleTestCase):
    def test_neighbours_keep_the_same_border(self):
        border = [[1, y / 10 + 0.02 * (y % 3)] for y in range(11)]
        border[0], border[-1] = [1, 0], [1, 1]
        west = [[0, 0], *border, [0, 1], [0, 0]]
        east = [[2, 0], [2, 1], *reversed(border), [2, 0]]
        image = render_svg([('a-1', {'type': 'Polygon', 'coordinates': [west]}),
                            (None, {'type': 'Polygon', 'coordinates': [east]})])
        first, second = (set(re.findall(r'[\d.]+ [\d.]+', path))
                         for path in re.findall(r' d="(.*?)"', image))
        self.assertIn('<path data-seat="a-1"', image)
        self.assertEqual(len(first & second), len(first) - 2)  # all but the two west corners


    def test_numbered_map(self):
        """Seat 2 is too small for its label, which sits in seat 1. The inset repeats seat 2."""
        def label(number, x, y):
            return f'<g><text transform="translate({x} {y})" font-size="1"><tspan>{number}</tspan></text></g>'
        image = ('<svg xmlns="http://www.w3.org/2000/svg"><g>'
                 '<polygon points="0 0 10 0 10 10 0 10"/><path d="M10,4h1v1h-1zM50,50l9,0,0,9z"/>'
                 f'</g><g>{label(1, 2, 5)}{label(2, 9, 5)}{label(2, 55, 53)}</g></svg>')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'map.svg')
            path.write_text(image)
            seats = read_seats(path, insets=[(40, 40, 60, 60)])
        self.assertEqual([number for number, _ in seats], [1, 2])
        self.assertEqual(len(seats[1][1]), 1)


class ImporterTests(TestCase):
    def setUp(self):
        import_parties()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, 'results.db')

    def write(self, seats_table, candidates_table, prefix, seats, candidates):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(f'CREATE TABLE {seats_table} (year, state, {prefix}_no, {prefix}_name, '
                       'reserved, electors, voters, source)')
            db.execute(f'CREATE TABLE {candidates_table} (year, state, {prefix}_no, {prefix}_name, '
                       'candidate, party, votes, postal, won)')
            db.executemany(f'INSERT INTO {seats_table} VALUES (?,?,?,?,?,?,?,?)', seats)
            db.executemany(f'INSERT INTO {candidates_table} VALUES (?,?,?,?,?,?,?,?,?)', candidates)

    def test_assembly(self):
        state = 'Arunachal Pradesh'
        self.write(
            'ae_constituencies', 'ae_candidates', 'ac',
            [(year, state, 1, 'LUMLA (ST)', 'ST', 100, 90, '') for year in (2019, 2024)],
            [(2019, state, 1, 'LUMLA (ST)', 'OLD WINNER', 'INC', 50, 0, 1),
             (2024, state, 1, 'LUMLA (ST)', 'NEW WINNER', 'BJP', 60, 5, 1),
             (2024, state, 1, 'LUMLA (ST)', 'SECOND', 'NEWPARTY', 25, 0, 0),
             (2024, state, 1, 'LUMLA (ST)', 'None of the Above', 'NOTA', 40, 0, 0)])
        for _ in range(2):  # running it again must not duplicate anything
            list(AssemblyImporter(self.path).run())

        election = Election.objects.get()
        self.assertEqual((election.year, election.state.slug), (2024, 'arunachal-pradesh'))
        seat = election.constituencies.get(number=1)
        self.assertEqual((seat.name, seat.reserved), ('Lumla', 'ST'))
        self.assertEqual((seat.leader.name, seat.runner_up.name, seat.margin), ('New Winner', 'Second', 35))
        self.assertEqual(seat.previous_party.code, 'INC')
        # Ten seats won unopposed are missing from the source and come from uncontested.csv.
        self.assertEqual(election.constituencies.count(), 11)
        self.assertEqual(election.constituencies.get(number=3).leader.name, 'Pema Khandu')

    def test_parliament_seats_after_surat_are_renumbered(self):
        seats = [('Surat', 24), ('Navsari', 24), ('Valsad', 25)]
        self.write(
            'constituencies', 'candidates', 'pc',
            [(2024, 'Gujarat', number, name, 'GEN', None, None, '') for name, number in seats],
            [(2024, 'Gujarat', number, name, f'{name} winner', 'BJP', 0, 0, 1) for name, number in seats])
        list(ParliamentImporter(self.path).run())
        self.assertEqual(list(Constituency.objects.values_list('number', 'name', 'leader__name')), [
            (24, 'Surat', 'Surat Winner'), (25, 'Navsari', 'Navsari Winner'), (26, 'Valsad', 'Valsad Winner')])


class SampleResults(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.kerala = State.objects.create(name='Kerala', slug='kerala')
        cls.assam = State.objects.create(name='Assam', slug='assam')
        cls.red = Party.objects.create(code='CPI(ML)(L)', short_name='RED', name='Red Party', color='#ff0000')
        cls.blue = Party.objects.create(code='BLU', short_name='BLU', name='Blue Party', color='#0000ff')
        cls.nota = Party.objects.create(code='NOTA', short_name='NOTA', name='None of the Above')
        assembly = Election.objects.create(kind='assembly', state=cls.kerala, year=2026)
        Election.objects.create(kind='assembly', state=cls.kerala, year=2021)
        parliament = Election.objects.create(kind='parliament', year=2024)
        cls.won = cls.add_seat(assembly, cls.kerala, 1, 'Manjeshwar', red=500, blue=300)
        cls.counting = cls.add_seat(assembly, cls.kerala, 2, 'Kasaragod', red=10, blue=40, declared=False)
        cls.add_seat(parliament, cls.kerala, 1, 'Kasaragod', red=900, blue=100)
        cls.add_seat(parliament, cls.assam, 1, 'Kokrajhar', red=100, blue=900)

    @classmethod
    def add_seat(cls, election, state, number, name, red, blue, declared=True):
        seat = Constituency.objects.create(
            election=election, state=state, number=number, name=name, declared=declared)
        for party, votes in ((cls.red, red), (cls.blue, blue), (cls.nota, 5000)):
            Candidate.objects.create(constituency=seat, name=f'{party} person', party=party, votes=votes)
        seat.update_result()
        return seat


class PageTests(SampleResults):
    def test_home_and_assembly_list(self):
        self.assertContains(self.client.get('/'), 'No votes are being counted')
        cards = self.client.get('/assembly/').context['cards']
        self.assertEqual([str(card['election']) for card in cards], ['Kerala 2026'])

    def test_local_bodies(self):
        page = self.client.get('/local-body/')
        self.assertContains(page, 'href="/local-body/kerala/"')
        self.assertEqual([state.name for state in page.context['states']], ['Kerala', 'Assam'])
        self.assertContains(self.client.get('/local-body/assam/'), 'Coming soon')
        self.assertTemplateUsed(self.client.get('/local-body/kerala/'), 'results/index.html')
        self.assertEqual(self.client.get('/local-body/nowhere/').status_code, 404)

    def test_pages_work_without_data(self):
        Election.objects.all().delete()
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/assembly/').status_code, 200)
        self.assertEqual(self.client.get('/parliament/india/').status_code, 404)

    def test_overview_counts_won_and_leading(self):
        context = self.client.get('/assembly/kerala/').context
        self.assertEqual({str(row['party']): (row['won'], row['leading']) for row in context['parties']},
                         {'RED': (1, 0), 'BLU': (0, 1)})
        self.assertEqual(context['map_seats']['kerala-1']['url'], '/assembly/kerala/1/')
        self.assertFalse(context['map_seats']['kerala-2']['declared'])

    def test_parliament_covers_india_or_one_state(self):
        self.assertEqual(len(self.client.get('/parliament/india/').context['seats']), 2)
        self.assertEqual(len(self.client.get('/parliament/assam/').context['seats']), 1)

    def test_constituency_filters(self):
        def names(query):
            page = self.client.get('/assembly/kerala/constituencies/', query).context['page']
            return [seat.name for seat in page]
        self.assertEqual(names({}), ['Manjeshwar', 'Kasaragod'])
        self.assertEqual(names({'party': 'CPI(ML)(L)', 'status': 'won'}), ['Manjeshwar'])
        self.assertEqual(names({'status': 'leading'}), ['Kasaragod'])
        self.assertEqual(names({'q': 'manj'}), ['Manjeshwar'])

    def test_constituency_puts_nota_last(self):
        candidates = self.client.get('/assembly/kerala/1/').context['candidates']
        self.assertEqual([(c.name, c.status) for c in candidates],
                         [('RED person', 'Won'), ('BLU person', 'Lost'), ('NOTA person', 'Lost')])
        self.assertContains(self.client.get('/assembly/kerala/2/'), 'Leading')
        self.assertContains(self.client.get('/assembly/kerala/1/votes/'), '5,800')

    def test_unknown_pages(self):
        for url in ('/assembly/india/', '/assembly/assam/', '/parliament/nowhere/', '/parliament/india/1/',
                    '/assembly/kerala/99/', '/assembly/kerala/constituencies/?party=NOPE'):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_rounds(self):
        url = '/assembly/kerala/2/rounds/'
        self.assertContains(self.client.get(url), 'No round has been counted yet')
        self.assertContains(self.client.get('/parliament/kerala/1/rounds/'), 'not available')
        red = self.counting.candidates.get(party=self.red)
        red.round_votes, red.postal_votes = '10,20,30', 5
        red.save()
        self.assertEqual(red.votes, 65)
        context = self.client.get(url).context
        self.assertEqual((context['current'], context['totals']), (3, {'previous': 30, 'votes': 30, 'total': 60}))
        self.assertEqual(self.client.get(url, {'round': 2}).context['totals']['votes'], 20)
        self.assertEqual(self.client.get(url, {'round': 99}).context['current'], 3)

    def test_home_follows_the_elections_under_way(self):
        def start(kind, state=None, **fields):
            Election.objects.update_or_create(
                kind=kind, state=state, year=2026, defaults={'under_way': True, **fields})

        def templates():
            return [template.name for template in self.client.get('/').templates]

        self.assertIn('elections/home.html', templates())
        start('local', self.kerala)
        self.assertIn('elections/home_local.html', templates())
        start('parliament-bye')
        self.assertIn('elections/bye_elections.html', templates())
        start('assembly', self.kerala, counted_on='2026-05-04')
        page = self.client.get('/')
        self.assertContains(page, 'Trends &amp; Results May-2026')
        self.assertEqual([tab['label'] for tab in page.context['tabs']], ['AC General Elections', 'PC Bye Elections'])
        start('assembly', self.assam, counted_on='2026-05-02')
        start('parliament', counted_on='2026-05-04')
        page = self.client.get('/')
        self.assertTemplateUsed(page, 'elections/home_parliament.html')
        self.assertEqual([election.state for election in page.context['states']], [self.kerala])
        self.assertEqual([election.state for election in page.context['counted_earlier']], [self.assam])


class ElectionAdminTests(SampleResults):
    url = '/admin/elections/election/'

    def setUp(self):
        self.client.force_login(User.objects.create_superuser('admin'))

    def add(self, **data):
        return self.client.post(f'{self.url}add/', {'under_way': 'on', **data})

    def test_new_election_starts_with_the_previous_seats(self):
        self.add(kind='assembly', state=self.kerala.pk, year=2031)
        election = Election.objects.get(year=2031)
        self.assertEqual([(seat.name, seat.declared, str(seat.previous_party)) for seat in election.constituencies.all()],
                         [('Manjeshwar', False, 'RED'), ('Kasaragod', False, 'BLU')])
        self.assertContains(self.client.get('/'), 'in progress')

    def test_bye_election_seats(self):
        self.assertContains(self.add(kind='assembly-bye', year=2027), 'Choose at least one seat')
        parliament_seat = Constituency.objects.get(name='Kokrajhar')
        self.assertContains(self.add(kind='assembly-bye', year=2027, seats=[parliament_seat.pk]), 'Choose only AC seats')

        self.add(kind='assembly-bye', year=2027, seats=[self.won.pk])
        election = Election.objects.get(kind='assembly-bye')
        kept = election.constituencies.get()
        self.assertContains(self.client.get('/'), 'Manjeshwar (1)')
        self.assertEqual(self.client.get('/assembly-bye/kerala/1/').status_code, 200)

        change = f'{self.url}{election.pk}/change/'
        self.assertEqual(self.client.get(change).context['adminform'].form.initial['seats'], [self.won.pk])
        self.client.post(change, {'year': 2027, 'seats': [self.won.pk, self.counting.pk]})
        self.assertEqual(election.constituencies.count(), 2)
        self.assertTrue(election.constituencies.filter(pk=kept.pk).exists())

    def test_state_is_checked(self):
        self.assertContains(self.add(kind='assembly', year=2031), 'Choose a state')
        self.assertContains(self.add(kind='parliament', state=self.kerala.pk, year=2029), 'Leave the state empty')

    def test_ticking_under_way_in_the_list(self):
        election = Election.objects.get(kind='parliament')
        self.client.post(self.url, {
            'form-TOTAL_FORMS': 1, 'form-INITIAL_FORMS': 1, 'form-0-id': election.pk,
            'form-0-under_way': 'on', '_save': 'Save'})
        self.assertTemplateUsed(self.client.get('/'), 'elections/home_parliament.html')
