from django.core.exceptions import ValidationError
from django.core.validators import validate_comma_separated_integer_list
from django.db import models
from django.urls import reverse


class State(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Party(models.Model):
    code = models.CharField(max_length=30, unique=True, help_text='Code used by the results source.')
    short_name = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    color = models.CharField(max_length=7, default='#8A94A6')

    class Meta:
        ordering = ['short_name']
        verbose_name_plural = 'parties'

    def __str__(self):
        return self.short_name


class Election(models.Model):
    class Kind(models.TextChoices):
        ASSEMBLY = 'assembly', 'State assembly'
        PARLIAMENT = 'parliament', 'Parliament (Lok Sabha)'
        ASSEMBLY_BYE = 'assembly-bye', 'Assembly bye-elections'
        PARLIAMENT_BYE = 'parliament-bye', 'Parliament bye-elections'
        LOCAL = 'local', 'Local bodies'

    kind = models.CharField(max_length=14, choices=Kind.choices)
    state = models.ForeignKey(
        State, null=True, blank=True, on_delete=models.PROTECT, related_name='elections',
        help_text='Only for state assembly and local body elections.',
    )
    year = models.PositiveSmallIntegerField()
    counted_on = models.DateField(null=True, blank=True, help_text='Day the votes are counted.')
    under_way = models.BooleanField(
        default=False,
        help_text='Show on the home page. Local bodies appear only when no other election is under way.')
    source_url = models.URLField(max_length=500, blank=True)

    class Meta:
        ordering = ['-under_way', '-year', '-counted_on', 'state__name']
        constraints = [
            models.UniqueConstraint(fields=['kind', 'state', 'year'], name='unique_state_election'),
            models.UniqueConstraint(
                fields=['kind', 'year'], condition=models.Q(kind='parliament'), name='unique_national_election'),
        ]

    def __str__(self):
        if self.is_bye:
            return f'{self.get_kind_display()} {self.period}'
        if self.kind == self.Kind.LOCAL:
            return f'{self.state} local bodies {self.year}'
        return f'{self.state or "Lok Sabha"} {self.year}'

    def clean(self):
        needs_state = self.kind in (self.Kind.ASSEMBLY, self.Kind.LOCAL)
        if needs_state != bool(self.state):
            raise ValidationError('Choose a state.' if needs_state else 'Leave the state empty for this kind.')

    @property
    def is_bye(self):
        return self.kind in (self.Kind.ASSEMBLY_BYE, self.Kind.PARLIAMENT_BYE)

    @property
    def is_parliament(self):
        return self.kind in (self.Kind.PARLIAMENT, self.Kind.PARLIAMENT_BYE)

    @property
    def period(self):
        return f'{self.counted_on:%B-%Y}' if self.counted_on else str(self.year)

    @classmethod
    def latest_assemblies(cls):
        """The current assembly election of each state, newest first."""
        latest = {}
        for election in cls.objects.filter(kind=cls.Kind.ASSEMBLY).select_related('state'):
            latest.setdefault(election.state_id, election)
        return list(latest.values())

    def add_seats(self, seats):
        """Start counting in these seats, copied from an earlier election."""
        Constituency.objects.bulk_create(
            Constituency(election=self, state_id=seat.state_id, number=seat.number, name=seat.name,
                         reserved=seat.reserved, declared=False,
                         previous_party=seat.leader and seat.leader.party)
            for seat in seats.select_related('leader__party'))

    def set_seats(self, seats):
        """Make these the seats of a bye-election, keeping the results already entered."""
        wanted = {(seat.state_id, seat.number): seat.pk for seat in seats}
        for seat in self.constituencies.all():
            if wanted.pop((seat.state_id, seat.number), None) is None:
                seat.delete()
        self.add_seats(Constituency.objects.filter(pk__in=wanted.values()))

    def copy_previous_seats(self):
        previous = Election.objects.filter(
            kind=self.kind, state=self.state, year__lt=self.year).order_by('-year').first()
        if previous:
            self.add_seats(previous.constituencies.all())


class Constituency(models.Model):
    class Reserved(models.TextChoices):
        GENERAL = 'GEN', 'General'
        SC = 'SC', 'SC'
        ST = 'ST', 'ST'

    election = models.ForeignKey(Election, on_delete=models.CASCADE, related_name='constituencies')
    state = models.ForeignKey(State, on_delete=models.PROTECT, related_name='constituencies')
    number = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=100)
    reserved = models.CharField(max_length=3, choices=Reserved.choices, default=Reserved.GENERAL)
    electors = models.PositiveIntegerField(null=True, blank=True)
    voters = models.PositiveIntegerField(null=True, blank=True)
    previous_party = models.ForeignKey(
        Party, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
        help_text='Winner of this seat at the previous general election.',
    )
    total_rounds = models.PositiveSmallIntegerField(null=True, blank=True, help_text='Rounds of counting planned.')
    declared = models.BooleanField(default=True, help_text='Untick while votes are being counted.')

    # Worked out from the candidates by update_result().
    leader = models.ForeignKey(
        'Candidate', null=True, blank=True, editable=False, on_delete=models.SET_NULL, related_name='+')
    runner_up = models.ForeignKey(
        'Candidate', null=True, blank=True, editable=False, on_delete=models.SET_NULL, related_name='+')
    margin = models.PositiveIntegerField(null=True, editable=False)

    class Meta:
        ordering = ['state__name', 'number']
        verbose_name_plural = 'constituencies'
        constraints = [
            models.UniqueConstraint(fields=['election', 'state', 'number'], name='unique_seat'),
        ]

    def __str__(self):
        return f'{self.number} - {self.name}'

    def get_absolute_url(self):
        return reverse('elections:constituency', args=[self.election.kind, self.state.slug, self.number])

    @property
    def map_key(self):
        """Matches the data-seat attribute in the SVG maps."""
        return f'{self.state.slug}-{self.number}'

    @property
    def turnout(self):
        return 100 * self.voters / self.electors if self.voters and self.electors else None

    def set_result(self, candidates):
        """Set the leader, runner-up and margin from this seat's candidates."""
        ranked = sorted((c for c in candidates if not c.is_nota), key=lambda c: -c.votes)
        self.leader = self.runner_up = self.margin = None
        if len(ranked) == 1:
            self.leader = ranked[0]  # elected unopposed
        elif ranked and ranked[0].votes:
            self.leader, self.runner_up = ranked[:2]
            self.margin = ranked[0].votes - ranked[1].votes

    def update_result(self):
        self.set_result(self.candidates.select_related('party'))
        self.save(update_fields=['leader', 'runner_up', 'margin'])


class Candidate(models.Model):
    constituency = models.ForeignKey(Constituency, on_delete=models.CASCADE, related_name='candidates')
    name = models.CharField(max_length=150)
    party = models.ForeignKey(Party, on_delete=models.PROTECT, related_name='candidates')
    votes = models.PositiveIntegerField(default=0)
    postal_votes = models.PositiveIntegerField(default=0, help_text='Included in votes.')
    round_votes = models.CharField(
        max_length=2000, blank=True, validators=[validate_comma_separated_integer_list],
        help_text='EVM votes in each round so far, such as 3209,3350. Votes are then added up for you.')

    class Meta:
        ordering = ['-votes', 'name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.round_votes:
            self.votes = sum(self.rounds) + self.postal_votes
        super().save(*args, **kwargs)

    @property
    def rounds(self):
        return [int(votes) for votes in self.round_votes.split(',')] if self.round_votes else []

    @property
    def is_nota(self):
        return self.party.code == 'NOTA'

    @property
    def evm_votes(self):
        return self.votes - self.postal_votes
