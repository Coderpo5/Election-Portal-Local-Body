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

    kind = models.CharField(max_length=10, choices=Kind.choices)
    state = models.ForeignKey(
        State, null=True, blank=True, on_delete=models.PROTECT, related_name='elections',
        help_text='Leave empty for a parliament election.',
    )
    year = models.PositiveSmallIntegerField()
    source_url = models.URLField(max_length=500, blank=True)

    class Meta:
        ordering = ['-year', 'state__name']
        constraints = [
            models.UniqueConstraint(fields=['kind', 'state', 'year'], name='unique_state_election'),
            models.UniqueConstraint(
                fields=['kind', 'year'], condition=models.Q(state=None), name='unique_national_election'),
        ]

    def __str__(self):
        return f'{self.state or "Lok Sabha"} {self.year}'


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

    class Meta:
        ordering = ['-votes', 'name']

    def __str__(self):
        return self.name

    @property
    def is_nota(self):
        return self.party.code == 'NOTA'

    @property
    def evm_votes(self):
        return self.votes - self.postal_votes
