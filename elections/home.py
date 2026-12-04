"""The home page. Its layout follows the elections marked as under way in the admin."""
from collections import defaultdict

from django.db.models import Count, Q
from django.shortcuts import render
from django.urls import reverse

from results.models import Front, LocalBody, Ward

from .models import Election
from .scope import INDIA, count_party_seats

Kind = Election.Kind
CARD_PARTIES = 5  # parties listed on a summary card


def home(request):
    under_way = elections_under_way()
    if Kind.PARLIAMENT in under_way:
        return parliament_home(request, under_way)
    if Kind.ASSEMBLY in under_way:
        return render(request, 'elections/home_assembly.html', {
            'period': under_way[Kind.ASSEMBLY][0].period,
            'cards': [election_card(election) for election in under_way[Kind.ASSEMBLY]],
            'tabs': election_tabs(under_way, Kind.ASSEMBLY),
        })
    for kind in (Kind.ASSEMBLY_BYE, Kind.PARLIAMENT_BYE):
        if kind in under_way:
            return bye_elections(request, under_way[kind][0])
    if Kind.LOCAL in under_way:
        return local_home(request, under_way[Kind.LOCAL])
    return render(request, 'elections/home.html')


def parliament_home(request, under_way):
    parliament = under_way[Kind.PARLIAMENT][0]
    states, counted_earlier = [], []
    for election in under_way.get(Kind.ASSEMBLY, []):
        earlier = (election.counted_on and parliament.counted_on
                   and election.counted_on < parliament.counted_on)
        (counted_earlier if earlier else states).append(election)
    return render(request, 'elections/home_parliament.html', {
        'parliament': parliament,
        'states': states,
        'counted_earlier': counted_earlier,
        'byes': [under_way[kind][0] for kind in (Kind.ASSEMBLY_BYE, Kind.PARLIAMENT_BYE) if kind in under_way],
    })


def bye_elections(request, election):
    return render(request, 'elections/bye_elections.html', {
        'election': election,
        'seats': election.constituencies.select_related('election', 'state', 'leader__party'),
        'tabs': election_tabs(elections_under_way(), election.kind),
    })


def local_home(request, elections):
    return render(request, 'elections/home_local.html', {
        'period': elections[0].period,
        'elections': elections,
        'total': Ward.objects.count(),
        'cards': [{'type': code, 'name': name, **local_body_card(code)}
                  for code, name in LocalBody.TYPE_CHOICES],
    })


def elections_under_way():
    """Elections under way, grouped by kind."""
    under_way = defaultdict(list)
    for election in Election.objects.filter(under_way=True).select_related('state'):
        under_way[election.kind].append(election)
    return under_way


def election_tabs(under_way, active):
    """Links between the general and bye-elections under way; none if there is only one kind."""
    tabs = []
    if Kind.PARLIAMENT in under_way:
        tabs.append({'label': 'General Elections', 'url': reverse('elections:home')})
    elif Kind.ASSEMBLY in under_way:
        tabs.append({'label': 'AC General Elections', 'url': reverse('elections:home'),
                     'active': active == Kind.ASSEMBLY})
    for kind, label in ((Kind.ASSEMBLY_BYE, 'AC Bye Elections'), (Kind.PARLIAMENT_BYE, 'PC Bye Elections')):
        if kind in under_way:
            tabs.append({'label': label, 'url': reverse('elections:overview', args=[kind, INDIA]),
                         'active': active == kind})
    return tabs if len(tabs) > 1 else []


def election_card(election):
    parties = count_party_seats(election.constituencies)
    return {
        'election': election,
        'parties': parties[:CARD_PARTIES],
        'known': sum(row['total'] for row in parties),
        'total': election.constituencies.count(),
    }


def local_body_card(lb_type):
    """Kerala's fronts in one type of local body."""
    in_type = Q(lead_wards__local_body__lb_type=lb_type)
    fronts = Front.objects.annotate(
        won=Count('lead_wards', filter=in_type & Q(lead_wards__status=Ward.DECLARED)),
        leading=Count('lead_wards', filter=in_type & Q(lead_wards__status=Ward.COUNTING)),
    ).order_by('-won', '-leading')
    return {
        'parties': [{'party': front, 'won': front.won, 'leading': front.leading} for front in fronts],
        'known': sum(front.won + front.leading for front in fronts),
        'total': Ward.objects.filter(local_body__lb_type=lb_type).count(),
    }
