from django.contrib import admin

from .models import Candidate, District, Election, Front, LocalBody, Party, Ward


@admin.register(Election)
class ElectionAdmin(admin.ModelAdmin):
    list_display = ('name', 'state_name', 'source_updated_at', 'imported_at', 'refresh_seconds')


@admin.register(Front)
class FrontAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'color', 'order')
    list_editable = ('name', 'color', 'order')


@admin.register(Party)
class PartyAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'front')
    list_editable = ('name', 'front')
    list_filter = ('front',)
    search_fields = ('code', 'name')


@admin.register(District)
class DistrictAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'order')
    list_editable = ('order',)


@admin.register(LocalBody)
class LocalBodyAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'lb_type', 'district', 'total_wards', 'majority_mark')
    list_filter = ('lb_type', 'district')
    search_fields = ('code', 'name')


class CandidateInline(admin.TabularInline):
    model = Candidate
    extra = 0
    fields = ('serial_no', 'name', 'name_ml', 'party', 'front', 'votes', 'rank')
    autocomplete_fields = ('party',)


@admin.register(Ward)
class WardAdmin(admin.ModelAdmin):
    list_display = ('code', 'number', 'name', 'local_body', 'status', 'lead_front',
                    'lead_candidate', 'lead_votes', 'candidates_loaded')
    list_filter = ('status', 'lead_front', 'local_body__lb_type', 'local_body__district')
    search_fields = ('code', 'name', 'lead_candidate', 'local_body__name')
    list_select_related = ('local_body', 'lead_front')
    autocomplete_fields = ('local_body',)
    inlines = [CandidateInline]
    actions = ['mark_declared', 'mark_counting']

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        ward = form.instance
        if ward.candidates.exists():
            # Keep the summary fields in step with candidates entered by hand.
            ward.lead_front = None
            ward.refresh_from_candidates()
            ward.candidates_loaded = True
            ward.save()

    @admin.action(description='Mark selected wards as declared')
    def mark_declared(self, request, queryset):
        queryset.update(status=Ward.DECLARED)

    @admin.action(description='Mark selected wards as counting')
    def mark_counting(self, request, queryset):
        queryset.update(status=Ward.COUNTING)


@admin.register(Candidate)
class CandidateAdmin(admin.ModelAdmin):
    list_display = ('name', 'ward', 'party', 'votes', 'rank')
    search_fields = ('name', 'name_ml', 'ward__code', 'ward__local_body__name')
    list_filter = ('party__front',)
    list_select_related = ('ward', 'ward__local_body', 'party')
    autocomplete_fields = ('ward', 'party')
