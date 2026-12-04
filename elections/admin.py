from django import forms
from django.contrib import admin
from django.contrib.admin.widgets import FilteredSelectMultiple

from .models import Candidate, Constituency, Election, Party, State


@admin.register(State)
class StateAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug']


@admin.register(Party)
class PartyAdmin(admin.ModelAdmin):
    list_display = ['short_name', 'name', 'color']
    search_fields = ['code', 'short_name', 'name']


class SeatsField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, seat):
        return f'{seat.state} {"PC" if seat.election.is_parliament else "AC"} {seat}'


class ElectionForm(forms.ModelForm):
    seats = SeatsField(
        Constituency.objects.none(), required=False, label='Bye-election seats',
        widget=FilteredSelectMultiple('seats', is_stacked=False),
        help_text='Only for bye-elections. AC is an assembly seat and PC a parliament seat. '
                  'Removing a seat deletes its bye-election result.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        general = [*Election.latest_assemblies(), Election.objects.filter(kind=Election.Kind.PARLIAMENT).first()]
        if self.instance.pk:
            general = [election for election in general
                       if election and election.is_parliament == self.instance.is_parliament]
        seats = Constituency.objects.filter(election__in=filter(None, general)).select_related('election', 'state')
        self.fields['seats'].queryset = seats
        if self.instance.pk and self.instance.is_bye:
            chosen = set(self.instance.constituencies.values_list('state', 'number'))
            self.initial['seats'] = [seat.pk for seat in seats if (seat.state_id, seat.number) in chosen]

    def clean(self):
        data = super().clean()
        election = Election(kind=data.get('kind') or self.instance.kind)
        if election.is_bye:
            seats = data.get('seats')
            if not seats:
                self.add_error('seats', 'Choose at least one seat.')
            elif any(seat.election.is_parliament != election.is_parliament for seat in seats):
                self.add_error('seats', 'Choose only AC seats for assembly and PC seats for parliament bye-elections.')
        return data


@admin.register(Election)
class ElectionAdmin(admin.ModelAdmin):
    """Tick "under way" in the list to choose what the home page shows."""
    form = ElectionForm
    list_display = ['__str__', 'kind', 'counted_on', 'under_way']
    list_editable = ['under_way']
    list_filter = ['under_way', 'kind']
    list_select_related = ['state']

    def get_readonly_fields(self, request, obj=None):
        return ['kind'] if obj else []

    def get_fields(self, request, obj=None):
        fields = ['kind', 'state', 'year', 'counted_on', 'under_way', 'source_url']
        return fields if obj and not obj.is_bye else [*fields, 'seats']

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        election = form.instance
        if election.is_bye:
            if 'seats' in form.cleaned_data:  # not when ticking "under way" in the list
                election.set_seats(form.cleaned_data['seats'])
        elif not election.constituencies.exists():
            election.copy_previous_seats()


class CandidateInline(admin.TabularInline):
    model = Candidate
    extra = 0
    autocomplete_fields = ['party']


@admin.register(Constituency)
class ConstituencyAdmin(admin.ModelAdmin):
    list_display = ['name', 'number', 'state', 'election', 'leader', 'margin', 'declared']
    list_filter = ['election__kind', 'declared', 'state']
    list_select_related = ['state', 'election__state', 'leader']
    search_fields = ['name']
    autocomplete_fields = ['previous_party']
    inlines = [CandidateInline]

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.update_result()
