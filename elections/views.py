from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render

from results.models import Election as LocalElection
from results.models import Front, Ward

from .models import Election, Party, State
from .scope import Scope, count_party_seats

CARD_PARTIES = 5          # parties listed on a summary card
CHART_PARTIES = 8         # parties named in a chart; the rest are "Others"
OTHERS_COLOR = '#D5D9E0'
PAGE_SIZE = 20


def home(request):
    parliament = Election.objects.filter(kind=Election.Kind.PARLIAMENT).first()
    assemblies = latest_assemblies()
    return render(request, 'elections/home.html', {
        'parliament': parliament and election_card(parliament),
        'assemblies': assemblies[:CARD_PARTIES],
        'assembly_count': len(assemblies),
        'local': local_body_card(),
    })


def assembly(request):
    return render(request, 'elections/assembly.html', {
        'cards': [election_card(election) for election in latest_assemblies()],
    })


def overview(request, kind, area):
    scope = Scope.find(kind, area)
    seats = list(scope.seats_with_results)
    parties = scope.party_seats()
    return render(request, 'elections/overview.html', {
        'scope': scope,
        'parties': parties,
        'totals': {key: sum(row[key] for row in parties) for key in ('won', 'leading', 'total')},
        'majority': len(seats) // 2 + 1 if len(seats) > 2 else None,
        'seats': seats,
        'states': State.objects.filter(
            constituencies__election=scope.election).distinct() if scope.is_parliament else None,
        'map_seats': {seat.map_key: map_seat(seat) for seat in seats},
        'seat_chart': chart_slices([(row['party'], row['total']) for row in parties]),
        'vote_chart': chart_slices(scope.party_votes()),
    })


def constituencies(request, kind, area):
    """Every seat in the area, optionally narrowed to one party, a status or a search."""
    scope = Scope.find(kind, area)
    seats = scope.seats_with_results.order_by('state__name', 'number')
    party = None
    if code := request.GET.get('party'):
        party = get_object_or_404(Party, code=code)
        seats = seats.filter(leader__party=party)
    status = request.GET.get('status')
    if status in ('won', 'leading'):
        seats = seats.filter(declared=status == 'won')
    if search := request.GET.get('q', '').strip():
        seats = seats.filter(Q(name__icontains=search) | Q(leader__name__icontains=search))
    filters = request.GET.copy()
    filters.pop('page', None)
    return render(request, 'elections/constituencies.html', {
        'scope': scope,
        'party': party,
        'status': status,
        'search': search,
        'filters': filters.urlencode(),
        'page': Paginator(seats, PAGE_SIZE).get_page(request.GET.get('page')),
    })


def constituency(request, kind, area, number):
    return render(request, 'elections/constituency.html', seat_context(kind, area, number))


def votes(request, kind, area, number):
    return render(request, 'elections/votes.html', seat_context(kind, area, number))


def seat_context(kind, area, number):
    scope = Scope.find(kind, area)
    seat = get_object_or_404(
        scope.seats_with_results.select_related('previous_party'), state=scope.state, number=number)
    candidates = sorted(seat.candidates.select_related('party'), key=lambda c: c.is_nota)
    total = sum(candidate.votes for candidate in candidates)
    for candidate in candidates:
        is_leader = candidate.pk == seat.leader_id
        candidate.status = (('Won' if is_leader else 'Lost') if seat.declared
                            else ('Leading' if is_leader else 'Trailing'))
        candidate.gap = seat.margin if is_leader else (
            seat.leader.votes - candidate.votes if seat.leader else None)
        candidate.share = 100 * candidate.votes / total if total else None
    return {
        'scope': scope,
        'seat': seat,
        'candidates': candidates,
        'total': total,
        'total_evm': sum(candidate.evm_votes for candidate in candidates),
        'total_postal': sum(candidate.postal_votes for candidate in candidates),
        'uncontested': len(candidates) == 1,
    }


def latest_assemblies():
    """The most recent assembly election of each state, newest first."""
    latest = {}
    for election in Election.objects.filter(kind=Election.Kind.ASSEMBLY).select_related('state'):
        latest.setdefault(election.state_id, election)
    return list(latest.values())


def election_card(election):
    parties = count_party_seats(election.constituencies)
    return {
        'election': election,
        'parties': parties[:CARD_PARTIES],
        'known': sum(row['total'] for row in parties),
        'total': election.constituencies.count(),
    }


def local_body_card():
    fronts = Front.objects.annotate(
        won=Count('lead_wards', filter=Q(lead_wards__status=Ward.DECLARED)),
        leading=Count('lead_wards', filter=Q(lead_wards__status=Ward.COUNTING)),
    ).order_by('-won')
    return {
        'election': LocalElection.objects.first(),
        'fronts': fronts,
        'known': sum(front.won + front.leading for front in fronts),
        'total': Ward.objects.count(),
    }


def map_seat(seat):
    """What the map needs to colour a seat and fill its tooltip."""
    leader, runner_up = seat.leader, seat.runner_up
    return {
        'name': str(seat),
        'url': seat.get_absolute_url(),
        'declared': seat.declared,
        'color': leader.party.color if leader else None,
        'leader': leader and f'{leader.name} ({leader.party})',
        'votes': leader.votes if leader else None,
        'runnerUp': runner_up and f'{runner_up.name} ({runner_up.party})',
        'margin': seat.margin,
    }


def chart_slices(totals):
    """The largest of these (party, value) pairs, with the rest added up as "Others"."""
    slices = [{'label': party.short_name, 'name': party.name, 'color': party.color, 'value': value}
              for party, value in totals[:CHART_PARTIES]]
    others = sum(value for _, value in totals[CHART_PARTIES:])
    if others:
        slices.append({'label': 'Others', 'name': 'All other parties',
                       'color': OTHERS_COLOR, 'value': others})
    return slices
