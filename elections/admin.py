from django.contrib import admin

from .models import Candidate, Constituency, Election, Party, State


@admin.register(State)
class StateAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug']


@admin.register(Party)
class PartyAdmin(admin.ModelAdmin):
    list_display = ['short_name', 'name', 'color']
    search_fields = ['code', 'short_name', 'name']


@admin.register(Election)
class ElectionAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'kind', 'year']
    list_filter = ['kind']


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
