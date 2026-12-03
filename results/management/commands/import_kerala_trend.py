"""Import Kerala local body election results from the SEC TREND site.

    python manage.py import_kerala_trend                    # districts, local bodies, wards
    python manage.py import_kerala_trend --candidates       # + every candidate (~24k requests)
    python manage.py import_kerala_trend --district D01001 --candidates
    python manage.py import_kerala_trend --candidates-only  # fill candidates for wards already stored

The ward pass stores each ward's leading/winning front, candidate and runner-up,
which is all the dashboard needs. --candidates adds the full contestant list
(party, votes) shown on the ward page.
"""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from results.kerala_trend import (
    DISTRICT_VIEW_TYPES, CaptchaRequired, TrendClient, TrendError, clean, strip_serial, to_int,
)
from results.models import Candidate, District, Election, Front, LocalBody, Party, Ward
from results.seed import UNKNOWN_FRONT_COLOR, ensure_fronts, ensure_parties
from results.transliterate import to_english


class Command(BaseCommand):
    help = 'Import Kerala local body election results from trend.sec.kerala.gov.in into the database.'

    def add_arguments(self, parser):
        parser.add_argument('--district', action='append', dest='districts', metavar='CODE',
                            help='Only import this district code (e.g. D01001). Repeatable.')
        parser.add_argument('--candidates', action='store_true',
                            help='Also import the full candidate list of every ward.')
        parser.add_argument('--candidates-only', action='store_true',
                            help='Skip the ward pass; fetch candidates for wards already in the DB '
                                 'that do not have them yet (add --force to refetch all).')
        parser.add_argument('--force', action='store_true',
                            help='With --candidates-only, refetch wards that already have candidates.')
        parser.add_argument('--workers', type=int, default=4,
                            help='Concurrent requests (default 4). Keep this low to be polite.')
        parser.add_argument('--delay', type=float, default=0.05,
                            help='Seconds each worker waits after a request (default 0.05).')
        parser.add_argument('--base-url', default=settings.KERALA_TREND_BASE)

    # ------------------------------------------------------------------

    def handle(self, *args, **opts):
        self.client = TrendClient(opts['base_url'], delay=opts['delay'])
        self.workers = max(1, opts['workers'])
        ensure_fronts(Front)
        ensure_parties(Party, Front)
        self.fronts = {f.code: f for f in Front.objects.all()}
        self.parties = {p.code: p for p in Party.objects.all()}
        self.election = Election.current()

        try:
            if opts['candidates_only']:
                wards = Ward.objects.all()
                if opts['districts']:
                    wards = wards.filter(local_body__district__code__in=opts['districts'])
                if not opts['force']:
                    wards = wards.filter(candidates_loaded=False)
                self.import_candidates(list(wards.values_list('code', flat=True)))
            else:
                districts = self.import_state(opts['districts'])
                lb_codes = self.import_local_bodies(districts)
                ward_codes = self.import_wards(lb_codes)
                if opts['candidates']:
                    self.import_candidates(ward_codes)
        except CaptchaRequired as exc:
            raise CommandError(f'{exc} Data imported so far has been kept; rerun to continue.')
        except TrendError as exc:
            raise CommandError(str(exc))

        self.learn_party_fronts()
        self.election.imported_at = timezone.now()
        self.election.save()
        self.stdout.write(self.style.SUCCESS(
            f'Done. {District.objects.count()} districts, {LocalBody.objects.count()} local bodies, '
            f'{Ward.objects.count()} wards, {Candidate.objects.count()} candidates.'
        ))

    # -- helpers --------------------------------------------------------

    def front(self, code):
        code = clean(code).upper()
        if not code:
            return None
        if code not in self.fronts:
            self.fronts[code] = Front.objects.get_or_create(
                code=code, defaults={'name': code, 'color': UNKNOWN_FRONT_COLOR, 'order': 50}
            )[0]
        return self.fronts[code]

    def party(self, code):
        code = clean(code)
        if not code:
            return None
        if code not in self.parties:
            self.parties[code] = Party.objects.get_or_create(code=code)[0]
        return self.parties[code]

    def fetch_all(self, items, fn, label):
        """Run fn(item) concurrently; yield (item, result) as they finish."""
        total = len(items)
        done = 0
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            futures = {pool.submit(fn, item): item for item in items}
            try:
                for fut in as_completed(futures):
                    done += 1
                    if done % 50 == 0 or done == total:
                        self.stdout.write(f'  {label}: {done}/{total}')
                    yield futures[fut], fut.result()
            except BaseException:
                for f in futures:
                    f.cancel()
                raise

    def mark_source_time(self, data):
        ut = ((data or {}).get('mdata') or {}).get('ut')
        if ut:
            self.election.source_updated_at = ut

    # -- passes ---------------------------------------------------------

    def import_state(self, only):
        self.stdout.write('Fetching state view...')
        data = self.client.state_view()
        if not data:
            raise CommandError('State view returned no data.')
        self.mark_source_time(data)
        names = {row[0]: clean(row[1]).title() for row in data.get('payload', [])}
        codes = [row[0] for row in data.get('total', [])] or sorted(names)
        districts = []
        for order, code in enumerate(codes, start=1):
            if only and code not in only:
                continue
            district, _ = District.objects.update_or_create(
                code=code, defaults={'name': names.get(code, code), 'order': order}
            )
            districts.append(district)
        if not districts:
            raise CommandError(f'No districts matched {only}.')
        self.stdout.write(f'  {len(districts)} districts')
        return districts

    def import_local_bodies(self, districts):
        self.stdout.write('Fetching local bodies...')
        jobs = [(d, t) for d in districts for t in DISTRICT_VIEW_TYPES]
        lb_codes = []
        for (district, _vt), data in self.fetch_all(
                jobs, lambda job: self.client.district_view(job[0].code, job[1]), 'district views'):
            for row in (data or {}).get('payload', []):
                code = clean(row[0])
                if not code or code[0] not in dict(LocalBody.TYPE_CHOICES):
                    continue
                total = to_int(row[2])
                LocalBody.objects.update_or_create(code=code, defaults={
                    'name': clean(row[1]),
                    'lb_type': code[0],
                    'district': district,
                    'total_wards': total,
                    'majority_mark': to_int(row[3]) or (total // 2 + 1),
                })
                lb_codes.append(code)
        self.stdout.write(f'  {len(lb_codes)} local bodies')
        return lb_codes

    def import_wards(self, lb_codes):
        self.stdout.write('Fetching wards...')
        lbs = {lb.code: lb for lb in LocalBody.objects.filter(code__in=lb_codes)}
        ward_codes = []
        for lb_code, data in self.fetch_all(lb_codes, self.client.ward_view, 'local bodies'):
            self.mark_source_time(data)
            rows = (data or {}).get('payload', [])
            with transaction.atomic():
                for row in rows:
                    ward_codes.append(self.save_ward(lbs[lb_code], row))
        self.election.save()
        self.stdout.write(f'  {len(ward_codes)} wards')
        return ward_codes

    def save_ward(self, lb, row):
        row = list(row) + [None] * (10 - len(row))
        code = clean(row[0])
        lead_votes = to_int(row[4])
        runner = strip_serial(row[8])
        declared = clean(row[6]).upper() == 'Y'
        if declared:
            status = Ward.DECLARED
        elif lead_votes > 0 or clean(row[3]):
            status = Ward.COUNTING
        else:
            status = Ward.PENDING
        ward, created = Ward.objects.get_or_create(
            code=code, defaults={'local_body': lb, 'number': to_int(code[-3:])}
        )
        ward.local_body = lb
        ward.number = to_int(code[-3:])
        ward.name = to_english(clean(row[5])).title()
        ward.status = status
        ward.lead_front = self.front(row[1])
        ward.lead_candidate_ml = clean(row[3])
        ward.lead_candidate = to_english(ward.lead_candidate_ml)
        ward.lead_votes = lead_votes
        ward.runner_candidate = to_english(runner)
        ward.runner_votes = to_int(row[9])
        if not ward.candidates_loaded:
            ward.candidate_count = (2 if runner else 1) if ward.lead_candidate else 0
        ward.save()
        return code

    def import_candidates(self, ward_codes):
        if not ward_codes:
            self.stdout.write('No wards need candidates.')
            return
        self.stdout.write(f'Fetching candidates for {len(ward_codes)} wards...')
        wards = {w.code: w for w in Ward.objects.filter(code__in=ward_codes).select_related('lead_front')}
        for ward_code, data in self.fetch_all(ward_codes, self.client.candidate_view, 'wards'):
            rows = (data or {}).get('payload', [])
            if rows:
                self.save_candidates(wards[ward_code], rows)

    @transaction.atomic
    def save_candidates(self, ward, rows):
        ward.candidates.all().delete()
        objs = []
        seen = set()
        for row in rows:
            row = list(row) + [None] * (7 - len(row))
            serial = to_int(row[1])
            while serial in seen:  # guard against duplicate serials
                serial += 1000
            seen.add(serial)
            name = clean(f'{clean(row[2])} {clean(row[3])}')
            objs.append(Candidate(
                ward=ward,
                serial_no=serial,
                name=to_english(name),
                name_ml=name,
                party=self.party(row[0]),
                votes=to_int(row[4]),
                rank=to_int(row[5]),
            ))
        objs.sort(key=lambda c: (c.rank or 999, -c.votes))
        # The ward view tells us which front the leader belongs to (this also
        # covers independents backed by a front), so record it on that candidate.
        if objs and ward.lead_front_id:
            objs[0].front = ward.lead_front
        Candidate.objects.bulk_create(objs)
        lead_front = ward.lead_front
        ward.refresh_from_candidates()
        ward.lead_front = lead_front or ward.lead_front
        ward.candidates_loaded = True
        ward.save()

    def learn_party_fronts(self):
        """Give parties without a front the front of (almost) all the wards they lead."""
        tally = defaultdict(Counter)
        for party_id, front_id in Ward.objects.filter(
                lead_party__isnull=False, lead_front__isnull=False, lead_party__front__isnull=True,
        ).values_list('lead_party_id', 'lead_front_id'):
            tally[party_id][front_id] += 1
        learned = 0
        for party_id, counts in tally.items():
            front_id, n = counts.most_common(1)[0]
            if n >= 2 and n / sum(counts.values()) >= 0.9:
                Party.objects.filter(pk=party_id).update(front_id=front_id)
                learned += 1
        if learned:
            self.stdout.write(f'Assigned fronts to {learned} parties from their winning wards.')
