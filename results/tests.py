from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .api import leader_of
from .models import Candidate, District, Election, Front, LocalBody, Party, Ward
from .transliterate import to_english


class ResultsDataMixin:
    """A tiny election: one district, a grama panchayat and a municipality."""

    @classmethod
    def setUpTestData(cls):
        cls.udf = Front.objects.get(code='UDF')
        cls.ldf = Front.objects.get(code='LDF')
        cls.nda = Front.objects.get(code='NDA')
        cls.inc = Party.objects.get(code='INC')
        cls.cpm = Party.objects.get(code='CPI(M)')
        cls.district = District.objects.create(code='D01001', name='Thiruvananthapuram', order=1)
        cls.gp = LocalBody.objects.create(code='G01001', name='Parassala', lb_type='G',
                                          district=cls.district, total_wards=5)
        cls.mun = LocalBody.objects.create(code='M01001', name='Neyyattinkara', lb_type='M',
                                           district=cls.district, total_wards=2)

        def ward(lb, n, status, front, cand='', votes=0, runner='', rvotes=0, count=2, name=''):
            return Ward.objects.create(
                code=f'{lb.code}{n:03d}', local_body=lb, number=n, name=name or f'Ward {n}',
                status=status, lead_front=front, lead_candidate=cand, lead_votes=votes,
                runner_candidate=runner, runner_votes=rvotes, candidate_count=count,
            )

        cls.w1 = ward(cls.gp, 1, Ward.DECLARED, cls.udf, 'Anil', 500, 'Babu', 400)
        cls.w2 = ward(cls.gp, 2, Ward.DECLARED, cls.udf, 'Cini', 300, 'Dev', 290)
        cls.w3 = ward(cls.gp, 3, Ward.DECLARED, cls.udf, 'Esha', 200, count=1, name='Kuzhivila')
        cls.w4 = ward(cls.gp, 4, Ward.COUNTING, cls.ldf, 'Faiz', 50, 'Gopi', 40)
        cls.w5 = ward(cls.gp, 5, Ward.PENDING, None, count=0)
        cls.m1 = ward(cls.mun, 1, Ward.DECLARED, cls.ldf, 'Hari', 700, 'Indu', 600)
        cls.m2 = ward(cls.mun, 2, Ward.DECLARED, cls.nda, 'Jaya', 800, 'Kiran', 100)

        Candidate.objects.create(ward=cls.w1, serial_no=1, name='Anil', party=cls.inc, votes=500, rank=1)
        Candidate.objects.create(ward=cls.w1, serial_no=2, name='Babu', party=cls.cpm, votes=400, rank=2)
        Candidate.objects.create(ward=cls.w1, serial_no=3, name='ചന്ദ്രൻ', votes=100, rank=0)
        cls.w1.lead_party = cls.inc
        cls.w1.candidates_loaded = True
        cls.w1.candidate_count = 3
        cls.w1.save()

    def setUp(self):
        cache.clear()

    def get_json(self, name, *args, **params):
        resp = self.client.get(reverse(f'results:{name}', args=args), params)
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        return resp.json()


class SummaryApiTests(ResultsDataMixin, TestCase):
    def test_totals_and_front_tally(self):
        data = self.get_json('api-summary')
        self.assertEqual(data['totals']['total'], 7)
        self.assertEqual(data['totals']['declared'], 5)
        self.assertEqual(data['totals']['counting'], 2)  # everything not yet declared
        self.assertEqual(data['totals']['pending'], 1)
        self.assertEqual(data['totals']['uncontested'], 1)
        fronts = {f['code']: f for f in data['fronts']}
        self.assertEqual((fronts['UDF']['won'], fronts['UDF']['leading']), (3, 0))
        self.assertEqual((fronts['LDF']['won'], fronts['LDF']['leading']), (1, 1))
        self.assertEqual(fronts['NDA']['won'], 1)
        # Parassala: UDF 3 of 5 seats (majority 3). Neyyattinkara: LDF 1 - NDA 1 tie.
        self.assertEqual(fronts['UDF']['lb_majority'], 1)
        self.assertEqual(data['lb_tie'], 1)
        self.assertEqual(data['districts'][0]['seats'], {'UDF': 3, 'LDF': 2, 'NDA': 1, 'OTH': 0})

    def test_type_filter(self):
        data = self.get_json('api-summary', type='M')
        self.assertEqual(data['totals']['total'], 2)
        self.assertEqual(data['totals']['local_bodies'], 1)
        types = {t['code']: t for t in data['types']}
        self.assertEqual(types['G']['wards'], 5)

    def test_unknown_type_is_ignored(self):
        self.assertEqual(self.get_json('api-summary', type='X')['totals']['total'], 7)

    def test_index_page_renders(self):
        resp = self.client.get(reverse('results:index'))
        self.assertContains(resp, 'results/js/app.js')
        self.assertContains(resp, 'APP_CONFIG')


class LeaderTests(TestCase):
    fronts = {'UDF': Front(code='UDF', name='UDF'), 'LDF': Front(code='LDF', name='LDF')}

    def test_majority(self):
        self.assertEqual(leader_of({'UDF': 7, 'LDF': 5}, 7, self.fronts)['state'], 'majority')

    def test_single_largest(self):
        leader = leader_of({'UDF': 6, 'LDF': 5}, 7, self.fronts)
        self.assertEqual((leader['code'], leader['state']), ('UDF', 'largest'))

    def test_tie_and_empty(self):
        self.assertEqual(leader_of({'UDF': 5, 'LDF': 5}, 7, self.fronts)['state'], 'tie')
        self.assertIsNone(leader_of({}, 7, self.fronts))


class DrillDownApiTests(ResultsDataMixin, TestCase):
    def test_district_detail(self):
        data = self.get_json('api-district', 'D01001', type='G')
        self.assertEqual([lb['code'] for lb in data['local_bodies']], ['G01001'])
        lb = data['local_bodies'][0]
        self.assertEqual((lb['total'], lb['declared'], lb['counting']), (5, 3, 2))
        self.assertEqual(lb['leader']['code'], 'UDF')
        self.assertEqual(lb['leader']['state'], 'majority')

    def test_local_body_detail_lists_wards(self):
        data = self.get_json('api-local-body', 'G01001')
        self.assertEqual([w['number'] for w in data['wards']], [1, 2, 3, 4, 5])
        self.assertEqual(data['wards'][0]['margin'], 100)
        self.assertTrue(data['wards'][2]['uncontested'])

    def test_ward_with_full_candidate_list(self):
        data = self.get_json('api-ward', 'G01001001')
        self.assertTrue(data['candidates_complete'])
        self.assertEqual([c['name'] for c in data['candidates']], ['Anil', 'Babu', 'ചന്ദ്രൻ'])
        self.assertEqual(data['total_votes'], 1000)
        self.assertEqual(data['candidates'][0]['share'], 50.0)
        self.assertEqual(data['candidates'][0]['front']['code'], 'UDF')  # via INC's front

    def test_ward_without_candidates_falls_back_to_leader_and_runner(self):
        data = self.get_json('api-ward', 'G01001002')
        self.assertFalse(data['candidates_complete'])
        self.assertEqual([c['name'] for c in data['candidates']], ['Cini', 'Dev'])

    def test_missing_ward_is_404(self):
        resp = self.client.get(reverse('results:api-ward', args=['NOPE']))
        self.assertEqual(resp.status_code, 404)


class FrontApiTests(ResultsDataMixin, TestCase):
    def test_won_and_leading_lists(self):
        won = self.get_json('api-front', 'LDF')
        self.assertEqual(won['summary']['won'], 1)
        self.assertEqual(won['summary']['leading'], 1)
        self.assertEqual([w['code'] for w in won['results']], ['M01001001'])
        leading = self.get_json('api-front', 'LDF', status='counting')
        self.assertEqual([w['code'] for w in leading['results']], ['G01001004'])

    def test_filters_and_search(self):
        data = self.get_json('api-front', 'UDF', district='D01001', q='kuzhi')
        self.assertEqual([w['code'] for w in data['results']], ['G01001003'])
        self.assertEqual(data['filters']['local_bodies'][0]['code'], 'G01001')

    def test_bad_status_is_404(self):
        resp = self.client.get(reverse('results:api-front', args=['UDF']), {'status': 'x'})
        self.assertEqual(resp.status_code, 404)


class OtherApiTests(ResultsDataMixin, TestCase):
    def test_uncontested(self):
        data = self.get_json('api-uncontested')
        self.assertEqual([w['code'] for w in data['results']], ['G01001003'])
        self.assertEqual(data['districts'][0]['count'], 1)

    def test_parties(self):
        data = self.get_json('api-parties')
        rows = {r['code']: r for r in data['results']}
        self.assertEqual(rows['INC']['won'], 1)
        self.assertEqual(rows['CPI(M)']['contested'], 1)
        self.assertEqual(data['coverage']['with_candidates'], 1)

    def test_search(self):
        data = self.get_json('api-search', q='parass')
        self.assertEqual([lb['code'] for lb in data['local_bodies']], ['G01001'])
        data = self.get_json('api-search', q='Jaya')
        self.assertEqual([w['code'] for w in data['wards']], ['M01001002'])
        self.assertEqual(self.get_json('api-search', q='a'), {'local_bodies': [], 'wards': []})

    def test_local_body_list_by_district(self):
        data = self.get_json('api-local-bodies', district='D01001', type='M')
        self.assertEqual([r['code'] for r in data['results']], ['M01001'])


class FakeTrend:
    """Answers the importer with canned TREND payloads."""

    def __init__(self, *args, **kwargs):
        pass

    def state_view(self):
        return {'mdata': {'ut': '13-Dec-25 18:00:00'},
                'total': [['D01001', 1, 0, 0, 0, 0]],
                'payload': [['D01001', 'THIRUVANANTHAPURAM', 'UDF', 1, 0, 0, 0, 0, 1]]}

    def district_view(self, district, view_type):
        if view_type == 'P':
            return {'payload': [['G01001', 'Parassala', '2', '2']]}
        return None

    def ward_view(self, lb_code):
        return {'payload': [
            ['G01001001', 'UDF', '1', 'Anil', '500', 'PUTHANKADA', 'Y', '2', '2 - Babu', '400'],
            ['G01001002', 'LDF', '3', 'Cini', '0', 'KOLLAM', '', '', '', '0'],
        ]}

    def candidate_view(self, ward_code):
        if ward_code == 'G01001001':
            return {'payload': [['IND', '1', '', 'Anil', '500', '1', 'Y'],
                                ['CPI(M)', '2', 'Adv.', 'Babu', '400', '2', 'Y']]}
        return {'payload': []}


class ImporterTests(TestCase):
    def run_import(self, *args):
        out = StringIO()
        with mock.patch('results.management.commands.import_kerala_trend.TrendClient', FakeTrend):
            call_command('import_kerala_trend', *args, '--workers', '1', stdout=out)
        return out.getvalue()

    def test_imports_wards_and_candidates(self):
        self.run_import('--candidates')
        lb = LocalBody.objects.get(code='G01001')
        self.assertEqual((lb.name, lb.lb_type, lb.majority_mark), ('Parassala', 'G', 2))
        w1 = Ward.objects.get(code='G01001001')
        self.assertEqual((w1.status, w1.lead_front.code, w1.runner_candidate), ('declared', 'UDF', 'Adv. Babu'))  # full name from candidate list
        self.assertEqual(w1.name, 'Puthankada')
        self.assertTrue(w1.candidates_loaded)
        self.assertEqual(w1.candidate_count, 2)
        anil = w1.candidates.get(serial_no=1)
        # An independent leading for UDF keeps the front reported by the ward view.
        self.assertEqual(anil.effective_front.code, 'UDF')
        self.assertEqual(w1.candidates.get(serial_no=2).name, 'Adv. Babu')
        w2 = Ward.objects.get(code='G01001002')
        self.assertEqual(w2.status, 'counting')  # has a leader, no votes yet, not declared
        self.assertEqual(Election.current().source_updated_at, '13-Dec-25 18:00:00')

    def test_reimport_is_idempotent(self):
        self.run_import('--candidates')
        self.run_import('--candidates')
        self.assertEqual(Ward.objects.count(), 2)
        self.assertEqual(Candidate.objects.count(), 2)


class EnglishNameTests(ResultsDataMixin, TestCase):
    def test_to_english(self):
        for malayalam, english in [
            ('കെ. സുരേഷ്', 'K. Suresh'),
            ('ബെന്\u200dസി ആർ', 'Bency R'),  # old-style chillu
            ('അഡ്വ. ജോർജ്ജ് തോമസ്', 'Adv. George Thomas'),
            ('സിജി', 'Siji'),
            ('കെപി രാജൻ', 'K P Rajan'),
            ('നിർമ്മല', 'Nirmala'),
            ('Anil Kumar', 'Anil Kumar'),
            ('', ''),
        ]:
            with self.subTest(malayalam):
                self.assertEqual(to_english(malayalam), english)

    def test_original_name_is_searchable(self):
        Ward.objects.filter(pk=self.m2.pk).update(lead_candidate_ml='ജയ')
        data = self.get_json('api-search', q='ജയ')
        self.assertEqual([w['code'] for w in data['wards']], ['M01001002'])


class AdminTests(ResultsDataMixin, TestCase):
    def test_editing_candidates_updates_ward_summary(self):
        admin_user = get_user_model().objects.create_superuser('admin', 'a@example.com', 'pw')
        self.client.force_login(admin_user)
        ward = self.w1
        url = reverse('admin:results_ward_change', args=[ward.pk])
        cands = list(ward.candidates.order_by('serial_no'))
        form = {
            'code': ward.code, 'local_body': ward.local_body_id, 'number': ward.number,
            'name': ward.name, 'status': 'declared', 'lead_front': '', 'lead_party': '',
            'lead_candidate': ward.lead_candidate, 'lead_votes': ward.lead_votes,
            'runner_candidate': ward.runner_candidate, 'runner_votes': ward.runner_votes,
            'candidate_count': 3, 'candidates_loaded': 'on',
            'candidates-TOTAL_FORMS': 3, 'candidates-INITIAL_FORMS': 3,
            'candidates-MIN_NUM_FORMS': 0, 'candidates-MAX_NUM_FORMS': 1000,
        }
        # Babu (CPI(M), LDF) overtakes Anil after a recount.
        for i, (c, votes, rank) in enumerate([(cands[0], 500, 2), (cands[1], 650, 1), (cands[2], 100, 0)]):
            form.update({
                f'candidates-{i}-id': c.pk, f'candidates-{i}-ward': ward.pk,
                f'candidates-{i}-serial_no': c.serial_no, f'candidates-{i}-name': c.name,
                f'candidates-{i}-party': c.party_id or '', f'candidates-{i}-front': '',
                f'candidates-{i}-votes': votes, f'candidates-{i}-rank': rank,
            })
        resp = self.client.post(url, form)
        self.assertEqual(resp.status_code, 302, resp.content[:2000])
        ward.refresh_from_db()
        self.assertEqual((ward.lead_candidate, ward.lead_front.code, ward.margin), ('Babu', 'LDF', 150))
