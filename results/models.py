from django.db import models


class Election(models.Model):
    """Single-row settings for the election being shown (titles, timestamps)."""

    name = models.CharField(max_length=200, default='Local Body Elections 2025')
    state_name = models.CharField(max_length=100, default='KERALA')
    commission_name = models.CharField(max_length=200, default='STATE ELECTION COMMISSION')
    disclaimer = models.TextField(
        default=(
            'The data presented here indicates counting trends and should not be '
            'treated as official until the Returning Officer declares the final results.'
        )
    )
    source_url = models.URLField(default='https://trend.sec.kerala.gov.in/', blank=True)
    source_updated_at = models.CharField(
        max_length=50, blank=True,
        help_text='Timestamp reported by the source system on the last import.',
    )
    imported_at = models.DateTimeField(null=True, blank=True)
    refresh_seconds = models.PositiveIntegerField(default=120)

    def __str__(self):
        return self.name

    @classmethod
    def current(cls):
        obj = cls.objects.first()
        return obj or cls.objects.create()


class Front(models.Model):
    """Political alliance (UDF / LDF / NDA / OTH)."""

    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=100)
    color = models.CharField(max_length=9, default='#64748b')
    order = models.PositiveIntegerField(default=99)

    class Meta:
        ordering = ['order', 'code']

    def __str__(self):
        return self.code


class Party(models.Model):
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=200, blank=True)
    front = models.ForeignKey(
        Front, null=True, blank=True, on_delete=models.SET_NULL, related_name='parties',
        help_text='Default front for candidates of this party.',
    )
    color = models.CharField(max_length=9, blank=True)

    class Meta:
        ordering = ['code']
        verbose_name_plural = 'parties'

    def __str__(self):
        return self.code

    @property
    def display_name(self):
        return self.name or self.code


class District(models.Model):
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=100)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'code']

    def __str__(self):
        return self.name


class LocalBody(models.Model):
    GRAMA = 'G'
    BLOCK = 'B'
    DISTRICT = 'D'
    MUNICIPALITY = 'M'
    CORPORATION = 'C'
    TYPE_CHOICES = [
        (GRAMA, 'Grama Panchayat'),
        (BLOCK, 'Block Panchayat'),
        (DISTRICT, 'District Panchayat'),
        (MUNICIPALITY, 'Municipality'),
        (CORPORATION, 'Corporation'),
    ]
    TYPE_ORDER = [GRAMA, BLOCK, DISTRICT, MUNICIPALITY, CORPORATION]

    code = models.CharField(max_length=12, unique=True)
    name = models.CharField(max_length=150)
    lb_type = models.CharField(max_length=1, choices=TYPE_CHOICES, db_index=True)
    district = models.ForeignKey(District, on_delete=models.CASCADE, related_name='local_bodies')
    total_wards = models.PositiveIntegerField(default=0)
    majority_mark = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['district__order', 'lb_type', 'name']
        verbose_name_plural = 'local bodies'

    def __str__(self):
        return f'{self.name} ({self.get_lb_type_display()})'

    def save(self, *args, **kwargs):
        if self.total_wards and not self.majority_mark:
            self.majority_mark = self.total_wards // 2 + 1
        super().save(*args, **kwargs)


class Ward(models.Model):
    PENDING = 'pending'
    COUNTING = 'counting'
    DECLARED = 'declared'
    STATUS_CHOICES = [
        (PENDING, 'Pending'),
        (COUNTING, 'Counting'),
        (DECLARED, 'Declared'),
    ]

    code = models.CharField(max_length=15, unique=True)
    local_body = models.ForeignKey(LocalBody, on_delete=models.CASCADE, related_name='wards')
    number = models.PositiveIntegerField()
    name = models.CharField(max_length=150, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING, db_index=True)

    # Current leader. While counting this is the leading candidate; once
    # declared it is the winner. Kept on the ward so totals are cheap to compute.
    lead_front = models.ForeignKey(
        Front, null=True, blank=True, on_delete=models.SET_NULL, related_name='lead_wards'
    )
    lead_party = models.ForeignKey(
        Party, null=True, blank=True, on_delete=models.SET_NULL, related_name='lead_wards'
    )
    lead_candidate = models.CharField(max_length=200, blank=True)
    lead_candidate_ml = models.CharField('lead candidate (Malayalam)', max_length=200, blank=True)
    lead_votes = models.PositiveIntegerField(default=0)
    runner_candidate = models.CharField(max_length=200, blank=True)
    runner_votes = models.PositiveIntegerField(default=0)
    candidate_count = models.PositiveIntegerField(
        default=0, help_text='Number of contestants (1 means uncontested).'
    )
    candidates_loaded = models.BooleanField(
        default=False, help_text='True once the full candidate list has been imported.'
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['local_body', 'number']

    def __str__(self):
        return f'{self.local_body.name} - Ward {self.number} {self.name}'.strip()

    @property
    def margin(self):
        return max(self.lead_votes - self.runner_votes, 0)

    @property
    def is_uncontested(self):
        return self.candidate_count == 1

    def refresh_from_candidates(self):
        """Recompute lead/runner fields from the candidate rows."""
        # Rank from the source decides ties (e.g. draw of lots); unranked rows go by votes.
        cands = sorted(
            self.candidates.select_related('party', 'party__front', 'front'),
            key=lambda c: (c.rank or 10_000, -c.votes, c.serial_no),
        )
        self.candidate_count = len(cands)
        if not cands:
            return
        top = cands[0]
        self.lead_candidate = top.name
        self.lead_candidate_ml = top.name_ml
        self.lead_votes = top.votes
        self.lead_party = top.party
        self.lead_front = top.effective_front or self.lead_front
        if len(cands) > 1:
            self.runner_candidate = cands[1].name
            self.runner_votes = cands[1].votes
        else:
            self.runner_candidate = ''
            self.runner_votes = 0
        if self.status == self.PENDING and top.votes > 0:
            self.status = self.COUNTING


class Candidate(models.Model):
    ward = models.ForeignKey(Ward, on_delete=models.CASCADE, related_name='candidates')
    serial_no = models.PositiveIntegerField(default=0)
    name = models.CharField(max_length=200)
    name_ml = models.CharField(
        'name (Malayalam)', max_length=200, blank=True, help_text='Name as published by the source.',
    )
    party = models.ForeignKey(
        Party, null=True, blank=True, on_delete=models.SET_NULL, related_name='candidates'
    )
    front = models.ForeignKey(
        Front, null=True, blank=True, on_delete=models.SET_NULL, related_name='candidates',
        help_text="Leave blank to use the party's front.",
    )
    votes = models.PositiveIntegerField(default=0)
    rank = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['ward', '-votes', 'serial_no']
        unique_together = ('ward', 'serial_no')

    def __str__(self):
        return self.name

    @property
    def effective_front(self):
        if self.front_id:
            return self.front
        return self.party.front if self.party_id and self.party.front_id else None
