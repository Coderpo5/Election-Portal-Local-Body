"""Turn constituency boundaries (GeoJSON) into small SVG maps.

Neighbouring seats share their border points, so each shared border is
simplified once and reused. That keeps the seats fitting together without gaps.
"""
import math
from collections import defaultdict
from xml.sax.saxutils import quoteattr

SIZE = 1000         # longest side of the map, in SVG units
TOLERANCE = 0.7     # how far a simplified border may move, in SVG units
MIN_ISLAND = 1.5    # islands smaller than this (both sides) are dropped


def render_svg(shapes, is_flat=False):
    """Return an SVG of `shapes`: a list of (seat key or None, GeoJSON geometry).

    Set `is_flat` for points taken from a drawn map instead of longitudes and latitudes.
    """
    polygons = [(key, _rings(geometry)) for key, geometry in shapes]
    project, width, height = _projection([ring for _, rings in polygons for ring in rings], is_flat)
    projected = [(key, [_drop_repeats(map(project, ring)) for ring in rings])
                 for key, rings in polygons]
    simplify = _border_simplifier([ring for _, rings in projected for ring in rings])

    paths = []
    for key, rings in projected:
        largest = max(rings, key=_extent)
        kept = [ring for ring in rings if ring is largest or _extent(ring) >= MIN_ISLAND]
        outline = ''.join(_path(simplify(ring)) for ring in kept)
        attribute = f' data-seat={quoteattr(key)}' if key else ''
        paths.append(f'<path{attribute} d="{outline}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}">\n'
            + '\n'.join(paths) + '\n</svg>\n')


def _rings(geometry):
    if geometry['type'] == 'Polygon':
        return geometry['coordinates']
    return [ring for polygon in geometry['coordinates'] for ring in polygon]


def _projection(rings, is_flat):
    lons = [point[0] for ring in rings for point in ring]
    lats = [point[1] for ring in rings for point in ring]
    west, north = min(lons), max(lats)
    squeeze = 1 if is_flat else math.cos(math.radians((min(lats) + north) / 2))
    width, height = (max(lons) - west) * squeeze, north - min(lats)
    scale = SIZE / max(width, height)

    def project(point):
        return (round((point[0] - west) * squeeze * scale, 1),
                round((north - point[1]) * scale, 1))

    return project, width * scale, height * scale


def _drop_repeats(points):
    """Ring as a list of distinct consecutive points, without the closing one."""
    ring = []
    for point in points:
        if not ring or ring[-1] != point:
            ring.append(point)
    if len(ring) > 1 and ring[0] == ring[-1]:
        ring.pop()
    return ring


def _extent(ring):
    xs, ys = zip(*ring)
    return max(max(xs) - min(xs), max(ys) - min(ys))


def _border_simplifier(rings):
    neighbours = defaultdict(set)
    for ring in rings:
        for i, point in enumerate(ring):
            neighbours[point].update((ring[i - 1], ring[(i + 1) % len(ring)]))
    # Points where borders meet or split stay fixed.
    fixed = {point for point, around in neighbours.items() if len(around) != 2}

    def simplify(ring):
        corners = [i for i, point in enumerate(ring) if point in fixed]
        if not corners:
            # An island, or a seat inside another: start from the same point either way round.
            corners = [ring.index(min(ring))]
        if len(corners) == 1:
            start = ring[corners[0]]
            far = max(range(len(ring)), key=lambda i: (math.dist(start, ring[i]), ring[i]))
            corners = sorted({corners[0], far})
        result = []
        for i, begin in enumerate(corners):
            end = corners[(i + 1) % len(corners)]
            border = ring[begin:end + 1] if end > begin else ring[begin:] + ring[:end + 1]
            result += _simplify_border(border)[:-1]
        return result

    return simplify


def _simplify_border(points):
    """Douglas-Peucker, giving the same result whichever end it starts from."""
    if points[0] > points[-1]:
        return _simplify_border(points[::-1])[::-1]
    keep = {0, len(points) - 1}
    spans = [(0, len(points) - 1)]
    while spans:
        first, last = spans.pop()
        farthest, distance = None, TOLERANCE
        for i in range(first + 1, last):
            away = _distance_to_segment(points[i], points[first], points[last])
            if away > distance:
                farthest, distance = i, away
        if farthest is not None:
            keep.add(farthest)
            spans += [(first, farthest), (farthest, last)]
    return [points[i] for i in sorted(keep)]


def _distance_to_segment(point, start, end):
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = dx * dx + dy * dy
    if not length:
        return math.dist(point, start)
    along = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length
    along = min(1, max(0, along))
    return math.dist(point, (start[0] + along * dx, start[1] + along * dy))


def _path(ring):
    return 'M' + 'L'.join(f'{x:.1f} {y:.1f}' for x, y in ring) + 'Z'
