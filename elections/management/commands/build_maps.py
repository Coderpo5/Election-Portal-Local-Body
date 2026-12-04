import json
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from elections.commons_maps import read_seats
from elections.maps import render_svg
from elections.states import state_slug

# These states were redrawn after the assembly boundary file was made, so they come from
# Wikimedia Commons maps. The boxes are insets that repeat some seats.
REDRAWN = {
    'assam': [(345, 583, 452, 686)],
    'jammu-kashmir': [(640, -1, 983, 301), (-1, 887, 182, 1053)],
}
# The assembly file still has Telangana inside Andhra Pradesh, as seats 1 to 119.
TELANGANA_SEATS = 119
# Drawn as one seat but covering a whole city: Ahmedabad, Surat and Indore.
WHOLE_CITIES = {'gujarat-44', 'gujarat-159', 'madhya-pradesh-204'}


class Command(BaseCommand):
    help = 'Build the SVG constituency maps from boundary files.'

    def add_arguments(self, parser):
        parser.add_argument('--assembly', help='GeoJSON with ST_NAME and AC_NO')
        parser.add_argument('--parliament', help='GeoJSON with st_name and pc_no')
        for state in REDRAWN:
            parser.add_argument(f'--{state}', dest=state, help='Numbered SVG from Wikimedia Commons')

    def handle(self, *args, **options):
        if options['assembly']:
            self.build_assembly(load(options['assembly']))
        if options['parliament']:
            self.build_parliament(load(options['parliament']))
        for state, insets in REDRAWN.items():
            if options[state]:
                self.build_redrawn(state, read_seats(options[state], insets))

    def build_assembly(self, features):
        states = defaultdict(list)
        for feature in features:
            state = state_slug(feature['properties']['ST_NAME'])
            number = feature['properties']['AC_NO']
            if state == 'andhra-pradesh':
                if number and number <= TELANGANA_SEATS:
                    state = 'telangana'
                elif number:
                    number -= TELANGANA_SEATS
            key = seat_key(state, number)
            states[state].append((None if key in WHOLE_CITIES else key, feature['geometry']))
        for state, shapes in states.items():
            if state not in REDRAWN:
                self.write('assembly', state, shapes)

    def build_parliament(self, features):
        states = defaultdict(list)
        for feature in features:
            state = state_slug(feature['properties']['st_name'])
            key = seat_key(state, feature['properties'].get('pc_no'))
            states[state].append((key, feature['geometry']))
        for state, shapes in states.items():
            self.write('parliament', state, shapes)
        self.write('parliament', 'india', [shape for shapes in states.values() for shape in shapes])

    def build_redrawn(self, state, seats):
        # SVG heights run downwards, unlike latitudes.
        self.write('assembly', state, [
            (seat_key(state, number),
             {'type': 'Polygon', 'coordinates': [[(x, -y) for x, y in ring] for ring in rings]})
            for number, rings in seats], is_flat=True)

    def write(self, kind, name, shapes, is_flat=False):
        shapes = [(key, geometry) for key, geometry in shapes if geometry]
        path = Path(settings.BASE_DIR, 'static', 'elections', 'maps', kind, f'{name}.svg')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_svg(shapes, is_flat), encoding='utf-8', newline='\n')
        self.stdout.write(f'{kind}/{name}: {len(shapes)} shapes, {path.stat().st_size // 1024} KB')


def load(path):
    with open(path, encoding='utf-8') as file:
        return json.load(file)['features']


def seat_key(state, number):
    return f'{state}-{int(number)}' if number else None
