"""What a results page covers: one state's assembly, or parliament for India or one state."""
from dataclasses import dataclass

from django.contrib.staticfiles import finders
from django.db.models import Count, Q, Sum
from django.http import Http404
from django.urls import reverse

from .models import Candidate, Election, Party, State

INDIA = 'india'


@dataclass
class Scope:
    election: Election
    state: State | None

    @classmethod
    def find(cls, kind, area):
        """The latest election of this kind for a state or for India; 404 if there is none."""
        elections = Election.objects.filter(kind=kind)
        if kind != Election.Kind.ASSEMBLY and area == INDIA:
            scope = cls(elections.first(), None)
        else:
            state = State.objects.filter(slug=area).first()
            if kind == Election.Kind.ASSEMBLY:
                elections = elections.filter(state=state, state__isnull=False)
            scope = cls(elections.first(), state)
            if state is None:
                raise Http404('Unknown state')
        if not scope.election or not scope.seats.exists():
            raise Http404('No results for this election')
        return scope

    @property
    def area(self):
        return self.state.slug if self.state else INDIA

    @property
    def area_name(self):
        return self.state.name if self.state else 'India'

    @property
    def title(self):
        house = 'Parliament (Lok Sabha)' if self.election.is_parliament else 'Legislative Assembly'
        prefix = 'Bye' if self.election.is_bye else 'General'
        return f'{prefix} Election to {house}: Results {self.election.year}'

    @property
    def seat_type(self):
        return 'Parliamentary Constituency' if self.election.is_parliament else 'Assembly Constituency'

    @property
    def seat_code(self):
        return 'PC' if self.election.is_parliament else 'AC'

    @property
    def url(self):
        return reverse('elections:overview', args=[self.election.kind, INDIA if self.election.is_bye else self.area])

    @property
    def constituencies_url(self):
        return reverse('elections:constituencies', args=[self.election.kind, self.area])

    @property
    def map_path(self):
        """Static path of the map, or None where no up-to-date boundaries exist."""
        path = f'elections/maps/{self.election.kind}/{self.area}.svg'
        return path if finders.find(path) else None

    @property
    def seats(self):
        seats = self.election.constituencies.all()
        return seats.filter(state=self.state) if self.state else seats

    @property
    def seats_with_results(self):
        return self.seats.select_related(
            'election', 'state', 'leader__party', 'runner_up__party')

    def party_seats(self):
        """Parties with seats won or leading, largest first."""
        return count_party_seats(self.seats)

    def party_votes(self):
        """(party, votes) pairs, largest first, including NOTA."""
        candidates = Candidate.objects.filter(constituency__election=self.election)
        if self.state:
            candidates = candidates.filter(constituency__state=self.state)
        totals = candidates.order_by().values('party').annotate(total=Sum('votes')).order_by('-total')
        parties = Party.objects.in_bulk([row['party'] for row in totals])
        return [(parties[row['party']], row['total']) for row in totals if row['total']]


def count_party_seats(seats):
    rows = list(seats.filter(leader__isnull=False).order_by().values('leader__party').annotate(
        won=Count('id', filter=Q(declared=True)),
        leading=Count('id', filter=Q(declared=False)),
        total=Count('id'),
    ).order_by('-total', 'leader__party__short_name'))
    parties = Party.objects.in_bulk([row['leader__party'] for row in rows])
    return [{'party': parties[row['leader__party']], 'won': row['won'],
             'leading': row['leading'], 'total': row['total']} for row in rows]
