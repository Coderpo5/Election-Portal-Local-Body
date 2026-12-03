"""Reference data that the importer and the initial data migration share."""

# code, name, colour, display order. Colours follow the Kerala TREND site.
FRONTS = [
    ('UDF', 'United Democratic Front', '#008000', 1),
    ('LDF', 'Left Democratic Front', '#CC0000', 2),
    ('NDA', 'National Democratic Alliance', '#FF9933', 3),
    ('OTH', 'Others', '#0099CC', 4),
]

# Parties whose front is unambiguous. Every other party's front is learned from
# the wards it won (see import_kerala_trend) and can be corrected in the admin.
PARTY_FRONTS = {
    'INC': ('Indian National Congress', 'UDF'),
    'IUML': ('Indian Union Muslim League', 'UDF'),
    'CPI(M)': ('Communist Party of India (Marxist)', 'LDF'),
    'CPI': ('Communist Party of India', 'LDF'),
    'BJP': ('Bharatiya Janata Party', 'NDA'),
}

# Fallback colour for fronts the source reports that are not listed above.
UNKNOWN_FRONT_COLOR = '#64748b'


def ensure_fronts(Front):
    for code, name, color, order in FRONTS:
        Front.objects.get_or_create(code=code, defaults={'name': name, 'color': color, 'order': order})


def ensure_parties(Party, Front):
    fronts = {f.code: f for f in Front.objects.all()}
    for code, (name, front_code) in PARTY_FRONTS.items():
        party, created = Party.objects.get_or_create(
            code=code, defaults={'name': name, 'front': fronts.get(front_code)}
        )
        if not created and not party.front_id:
            party.front = fronts.get(front_code)
            party.name = party.name or name
            party.save(update_fields=['front', 'name'])
