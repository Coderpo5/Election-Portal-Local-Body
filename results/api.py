"""Read-only JSON API that the single-page frontend (static/results/js/app.js) uses.

Every number is computed from the database, so results change as soon as the
importer (or an admin edit) updates a ward.
"""

from collections import defaultdict

from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import cache_page
from django.views.decorators.http import require_GET

from .models import Candidate, District, Election, Front, LocalBody, Party, Ward

TYPE_LABELS = dict(LocalBody.TYPE_CHOICES)
PAGE_SIZE = 100
# Results only change on import or admin edits; a short cache keeps many
# auto-refreshing browsers from recomputing the same aggregates.
CACHE_SECONDS = 10


def endpoint(view):
    return require_GET(cache_page(CACHE_SECONDS)(view))


# -- helpers -----------------------------------------------------------------

def lb_type_param(request):
    value = (request.GET.get('type') or '').upper()
    return value if value in TYPE_LABELS else ''


def fronts_list():
    return list(Front.objects.all())


def front_json(front):
    if front is None:
        return None
    return {'code': front.code, 'name': front.name, 'color': front.color}


def election_json():
    e = Election.current()
    return {
        'name': e.name,
        'state_name': e.state_name,
        'commission_name': e.commission_name,
        'disclaimer': e.disclaimer,
        'source_url': e.source_url,
        'source_updated_at': e.source_updated_at,
        'imported_at': e.imported_at.isoformat() if e.imported_at else None,
        'refresh_seconds': e.refresh_seconds,
    }


def ward_queryset(lb_type='', district=None, local_body=None):
    qs = Ward.objects.all()
    if lb_type:
        qs = qs.filter(local_body__lb_type=lb_type)
    if district is not None:
        qs = qs.filter(local_body__district=district)
    if local_body is not None:
        qs = qs.filter(local_body=local_body)
    return qs


def status_counts(qs):
    counts = dict(qs.values_list('status').annotate(n=Count('id')))
    total = sum(counts.values())
    declared = counts.get(Ward.DECLARED, 0)
    return {
        'total': total,
        'declared': declared,
        'counting': total - declared,  # not yet declared, as on the reference site
        'in_progress': counts.get(Ward.COUNTING, 0),
        'pending': counts.get(Ward.PENDING, 0),
    }


def front_tally(qs, fronts):
    """Wards won (declared) and leading (counting) per front."""
    won, leading = defaultdict(int), defaultdict(int)
    for code, status, n in (qs.filter(lead_front__isnull=False)
                            .values_list('lead_front__code', 'status')
                            .annotate(n=Count('id'))):
        if status == Ward.DECLARED:
            won[code] += n
        elif status == Ward.COUNTING:
            leading[code] += n
    return [
        {**front_json(f), 'won': won[f.code], 'leading': leading[f.code],
         'total': won[f.code] + leading[f.code]}
        for f in fronts
    ]


def local_body_rows(lb_qs, fronts):
    """Summary rows for local bodies, including each one's leading front."""
    lbs = list(lb_qs.select_related('district'))
    seats = defaultdict(lambda: defaultdict(int))
    status = defaultdict(lambda: defaultdict(int))
    for lb_id, code, st, n in (Ward.objects.filter(local_body__in=lb_qs.values('pk'))
                               .values_list('local_body_id', 'lead_front__code', 'status')
                               .annotate(n=Count('id'))):
        status[lb_id][st] += n
        if code and st != Ward.PENDING:
            seats[lb_id][code] += n
    front_by_code = {f.code: f for f in fronts}
    rows = []
    for lb in lbs:
        total = sum(status[lb.id].values()) or lb.total_wards
        declared = status[lb.id][Ward.DECLARED]
        rows.append({
            'code': lb.code,
            'name': lb.name,
            'type': lb.lb_type,
            'type_label': lb.get_lb_type_display(),
            'district': {'code': lb.district.code, 'name': lb.district.name},
            'total': total,
            'declared': declared,
            'counting': total - declared,
            'majority_mark': lb.majority_mark,
            'seats': {f.code: seats[lb.id][f.code] for f in fronts},
            'leader': leader_of(seats[lb.id], lb.majority_mark, front_by_code),
        })
    return rows


def leader_of(seats, majority_mark, front_by_code):
    """Who controls a local body: majority, single largest front, or a tie."""
    ranked = sorted(((n, code) for code, n in seats.items() if n), reverse=True)
    if not ranked:
        return None
    top_n, top_code = ranked[0]
    tied = len(ranked) > 1 and ranked[1][0] == top_n
    front = front_by_code.get(top_code)
    return {
        **(front_json(front) or {'code': top_code, 'name': top_code, 'color': '#64748b'}),
        'seats': top_n,
        'state': 'tie' if tied else ('majority' if top_n >= majority_mark else 'largest'),
    }


def local_body_control(rows, fronts):
    """How many local bodies each front controls (majority / single largest)."""
    out = {f.code: {'majority': 0, 'largest': 0} for f in fronts}
    tie = 0
    for row in rows:
        leader = row['leader']
        if not leader:
            continue
        if leader['state'] == 'tie':
            tie += 1
        elif leader['code'] in out:
            out[leader['code']][leader['state']] += 1
    return out, tie


def ward_row(w):
    return {
        'code': w.code,
        'number': w.number,
        'name': w.name,
        'status': w.status,
        'uncontested': w.is_uncontested,
        'candidate_count': w.candidate_count,
        'front': front_json(w.lead_front),
        'party': w.lead_party.code if w.lead_party_id else None,
        'candidate': w.lead_candidate,
        'votes': w.lead_votes,
        'runner_candidate': w.runner_candidate,
        'runner_votes': w.runner_votes,
        'margin': w.margin,
    }


def ward_location(w):
    lb = w.local_body
    return {
        'local_body': {'code': lb.code, 'name': lb.name, 'type': lb.lb_type,
                       'type_label': lb.get_lb_type_display()},
        'district': {'code': lb.district.code, 'name': lb.district.name},
    }


def ward_rows_with_location(qs):
    qs = qs.select_related('lead_front', 'lead_party', 'local_body', 'local_body__district')
    return [{**ward_row(w), **ward_location(w)} for w in qs]


def paginate(request, qs):
    try:
        page_no = max(1, int(request.GET.get('page', 1)))
    except ValueError:
        page_no = 1
    paginator = Paginator(qs, PAGE_SIZE)
    page = paginator.get_page(page_no)
    return {
        'count': paginator.count,
        'page': page.number,
        'pages': paginator.num_pages,
        'results': ward_rows_with_location(page.object_list),
    }


# -- endpoints ---------------------------------------------------------------

@endpoint
def summary(request):
    lb_type = lb_type_param(request)
    fronts = fronts_list()
    wards = ward_queryset(lb_type)
    lbs = LocalBody.objects.all()
    if lb_type:
        lbs = lbs.filter(lb_type=lb_type)
    lb_rows = local_body_rows(lbs, fronts)
    control, tie = local_body_control(lb_rows, fronts)

    by_district = defaultdict(lambda: {'local_bodies': 0, 'total': 0, 'declared': 0,
                                       'seats': defaultdict(int)})
    for row in lb_rows:
        d = by_district[row['district']['code']]
        d['local_bodies'] += 1
        d['total'] += row['total']
        d['declared'] += row['declared']
        for code, n in row['seats'].items():
            d['seats'][code] += n
    districts = []
    for district in District.objects.all():
        d = by_district.get(district.code)
        if not d:
            continue
        districts.append({
            'code': district.code, 'name': district.name,
            'local_bodies': d['local_bodies'], 'total': d['total'],
            'declared': d['declared'], 'counting': d['total'] - d['declared'],
            'seats': dict(d['seats']),
        })

    type_counts = dict(LocalBody.objects.values_list('lb_type').annotate(n=Count('id')))
    ward_counts = dict(Ward.objects.values_list('local_body__lb_type').annotate(n=Count('id')))
    return JsonResponse({
        'election': election_json(),
        'type': lb_type,
        'types': [
            {'code': code, 'label': TYPE_LABELS[code],
             'local_bodies': type_counts.get(code, 0), 'wards': ward_counts.get(code, 0)}
            for code in LocalBody.TYPE_ORDER
        ],
        'totals': {
            **status_counts(wards),
            'local_bodies': len(lb_rows),
            'uncontested': wards.filter(candidate_count=1).count(),
        },
        'fronts': [
            {**f, 'lb_majority': control[f['code']]['majority'],
             'lb_largest': control[f['code']]['largest']}
            for f in front_tally(wards, fronts)
        ],
        'lb_tie': tie,
        'districts': districts,
    })


@endpoint
def local_body_list(request):
    lb_type = lb_type_param(request)
    lbs = LocalBody.objects.all()
    if lb_type:
        lbs = lbs.filter(lb_type=lb_type)
    if request.GET.get('district'):
        lbs = lbs.filter(district__code=request.GET['district'])
    return JsonResponse({'type': lb_type, 'results': local_body_rows(lbs, fronts_list())})


@endpoint
def district_detail(request, code):
    district = get_object_or_404(District, code=code)
    lb_type = lb_type_param(request)
    fronts = fronts_list()
    lbs = district.local_bodies.all()
    if lb_type:
        lbs = lbs.filter(lb_type=lb_type)
    rows = local_body_rows(lbs, fronts)
    wards = ward_queryset(lb_type, district=district)
    control, tie = local_body_control(rows, fronts)
    return JsonResponse({
        'district': {'code': district.code, 'name': district.name},
        'type': lb_type,
        'totals': {**status_counts(wards), 'local_bodies': len(rows)},
        'fronts': [
            {**f, 'lb_majority': control[f['code']]['majority'],
             'lb_largest': control[f['code']]['largest']}
            for f in front_tally(wards, fronts)
        ],
        'lb_tie': tie,
        'local_bodies': rows,
    })


@endpoint
def local_body_detail(request, code):
    lb = get_object_or_404(LocalBody.objects.select_related('district'), code=code)
    fronts = fronts_list()
    row = local_body_rows(LocalBody.objects.filter(pk=lb.pk), fronts)[0]
    wards = lb.wards.select_related('lead_front', 'lead_party')
    return JsonResponse({
        'local_body': row,
        'totals': status_counts(lb.wards.all()),
        'fronts': front_tally(lb.wards.all(), fronts),
        'wards': [ward_row(w) for w in wards],
    })


@endpoint
def ward_detail(request, code):
    ward = get_object_or_404(
        Ward.objects.select_related('local_body', 'local_body__district', 'lead_front', 'lead_party'),
        code=code,
    )
    candidates = []
    if ward.candidates_loaded:
        cands = sorted(
            ward.candidates.select_related('party', 'party__front', 'front'),
            key=lambda c: (c.rank or 10_000, -c.votes, c.serial_no),
        )
        for c in cands:
            front = c.effective_front
            candidates.append({
                'serial_no': c.serial_no,
                'name': c.name,
                'party': c.party.code if c.party_id else None,
                'party_name': c.party.display_name if c.party_id else None,
                'front': front_json(front),
                'votes': c.votes,
                'rank': c.rank,
            })
    else:
        # Only the leader and runner-up are known until candidates are imported.
        if ward.lead_candidate:
            candidates.append({
                'serial_no': 1, 'name': ward.lead_candidate,
                'party': ward.lead_party.code if ward.lead_party_id else None,
                'party_name': ward.lead_party.display_name if ward.lead_party_id else None,
                'front': front_json(ward.lead_front), 'votes': ward.lead_votes, 'rank': 1,
            })
        if ward.runner_candidate:
            candidates.append({
                'serial_no': 2, 'name': ward.runner_candidate, 'party': None, 'party_name': None,
                'front': None, 'votes': ward.runner_votes, 'rank': 2,
            })
    total_votes = sum(c['votes'] for c in candidates)
    for c in candidates:
        c['share'] = round(c['votes'] * 100 / total_votes, 2) if total_votes else 0
    return JsonResponse({
        'ward': ward_row(ward),
        **ward_location(ward),
        'candidates': candidates,
        'candidates_complete': ward.candidates_loaded,
        'total_votes': total_votes,
    })


@endpoint
def front_detail(request, code):
    front = get_object_or_404(Front, code=code)
    lb_type = lb_type_param(request)
    base = ward_queryset(lb_type).filter(lead_front=front)
    district_code = request.GET.get('district') or ''
    lb_code = request.GET.get('local_body') or ''
    query = (request.GET.get('q') or '').strip()

    filtered = base
    if district_code:
        filtered = filtered.filter(local_body__district__code=district_code)
    if lb_code:
        filtered = filtered.filter(local_body__code=lb_code)
    if query:
        filtered = filtered.filter(
            Q(name__icontains=query) | Q(lead_candidate__icontains=query)
            | Q(lead_candidate_ml__icontains=query)
            | Q(local_body__name__icontains=query) | Q(code__iexact=query)
        )

    status = request.GET.get('status', Ward.DECLARED)
    if status not in (Ward.DECLARED, Ward.COUNTING):
        raise Http404('status must be declared or counting')
    listing = filtered.filter(status=status).order_by(
        'local_body__district__order', 'local_body__lb_type', 'local_body__name', 'number')

    districts = (base.values('local_body__district__code', 'local_body__district__name')
                 .annotate(n=Count('id')).order_by('local_body__district__order'))
    local_bodies = []
    if district_code:
        local_bodies = [
            {'code': r['local_body__code'], 'name': r['local_body__name'], 'count': r['n'],
             'type_label': TYPE_LABELS.get(r['local_body__lb_type'], '')}
            for r in (base.filter(local_body__district__code=district_code)
                      .values('local_body__code', 'local_body__name', 'local_body__lb_type')
                      .annotate(n=Count('id')).order_by('local_body__lb_type', 'local_body__name'))
        ]

    lbs = LocalBody.objects.all()
    if lb_type:
        lbs = lbs.filter(lb_type=lb_type)
    control, _tie = local_body_control(local_body_rows(lbs, fronts_list()), fronts_list())

    return JsonResponse({
        'front': front_json(front),
        'type': lb_type,
        'summary': {
            'won': base.filter(status=Ward.DECLARED).count(),
            'leading': base.filter(status=Ward.COUNTING).count(),
            'districts': districts.count(),
            'local_bodies': base.values('local_body').distinct().count(),
            'lb_majority': control.get(front.code, {}).get('majority', 0),
        },
        'filters': {
            'districts': [{'code': r['local_body__district__code'],
                           'name': r['local_body__district__name'], 'count': r['n']}
                          for r in districts],
            'local_bodies': local_bodies,
        },
        'status': status,
        **paginate(request, listing),
    })


@endpoint
def uncontested(request):
    lb_type = lb_type_param(request)
    qs = ward_queryset(lb_type).filter(candidate_count=1)
    if request.GET.get('district'):
        qs = qs.filter(local_body__district__code=request.GET['district'])
    qs = qs.order_by('local_body__district__order', 'local_body__lb_type',
                     'local_body__name', 'number')
    by_district = (ward_queryset(lb_type).filter(candidate_count=1)
                   .values('local_body__district__code', 'local_body__district__name')
                   .annotate(n=Count('id')).order_by('local_body__district__order'))
    return JsonResponse({
        'type': lb_type,
        'districts': [{'code': r['local_body__district__code'],
                       'name': r['local_body__district__name'], 'count': r['n']}
                      for r in by_district],
        'results': ward_rows_with_location(qs),
    })


@endpoint
def party_list(request):
    """Wards won/leading per party (needs candidates imported to be complete)."""
    lb_type = lb_type_param(request)
    wards = ward_queryset(lb_type).filter(lead_party__isnull=False)
    tally = defaultdict(lambda: {'won': 0, 'leading': 0})
    for party_id, status, n in wards.values_list('lead_party_id', 'status').annotate(n=Count('id')):
        if status == Ward.DECLARED:
            tally[party_id]['won'] += n
        elif status == Ward.COUNTING:
            tally[party_id]['leading'] += n
    contested = dict(Candidate.objects.filter(ward__in=ward_queryset(lb_type))
                     .values_list('party_id').annotate(n=Count('id')))
    parties = Party.objects.filter(pk__in=set(tally) | set(contested)).select_related('front')
    rows = [{
        'code': p.code, 'name': p.display_name, 'front': front_json(p.front),
        'won': tally[p.id]['won'], 'leading': tally[p.id]['leading'],
        'contested': contested.get(p.id, 0),
    } for p in parties]
    rows.sort(key=lambda r: (-(r['won'] + r['leading']), -r['contested'], r['code']))
    total_wards = ward_queryset(lb_type).count()
    with_party = ward_queryset(lb_type).filter(candidates_loaded=True).count()
    return JsonResponse({
        'type': lb_type,
        'coverage': {'wards': total_wards, 'with_candidates': with_party},
        'results': rows,
    })


@endpoint
def search(request):
    query = (request.GET.get('q') or '').strip()
    if len(query) < 2:
        return JsonResponse({'local_bodies': [], 'wards': []})
    lbs = (LocalBody.objects.filter(name__icontains=query).select_related('district')[:15])
    wards = (Ward.objects.filter(Q(name__icontains=query) | Q(lead_candidate__icontains=query)
            | Q(lead_candidate_ml__icontains=query)
                                 | Q(code__iexact=query))
             .select_related('local_body', 'local_body__district', 'lead_front', 'lead_party')[:25])
    return JsonResponse({
        'local_bodies': [{'code': lb.code, 'name': lb.name, 'type_label': lb.get_lb_type_display(),
                          'district': lb.district.name} for lb in lbs],
        'wards': [{**ward_row(w), **ward_location(w)} for w in wards],
    })
