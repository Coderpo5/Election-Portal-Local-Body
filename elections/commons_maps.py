"""Read constituency outlines from the numbered Wikimedia Commons maps.

In these SVGs every seat is one shape and its number is a separate text label,
so a seat is found by looking for the shape its label sits in.
"""
import math
import re
import xml.etree.ElementTree as ET

CURVE_STEPS = 4
NUMBERS_PER_COMMAND = {'M': 2, 'L': 2, 'H': 1, 'V': 1, 'C': 6, 'S': 4, 'Z': 0}


def read_seats(path, insets=()):
    """Return (seat number, rings) for each shape; the number is None if it has no label.

    `insets` are the (left, top, right, bottom) of enlarged copies of some seats, to leave out.
    """
    root = ET.parse(path).getroot()
    shapes = [[ring for ring in _rings(element) if not any(_within(ring, inset) for inset in insets)]
              for element in _seat_layer(root)]
    found = [[] for _ in shapes]
    for number, point in _labels(root).items():
        for labels, rings in zip(found, shapes):
            if _contains(rings, point):
                labels.append((number, point))

    # Labels of tiny seats can land in a neighbour. Move them to the nearest shape without one.
    empty = [i for i, labels in enumerate(found) if not labels]
    moves = sorted(
        (min(math.dist(point, corner) for ring in shapes[i] for corner in ring), i, (number, point), labels)
        for labels in found if len(labels) > 1 for number, point in labels for i in empty)
    for _, i, label, labels in moves:
        if not found[i] and len(labels) > 1:
            labels.remove(label)
            found[i].append(label)
    return [(labels[0][0] if labels else None, rings) for labels, rings in zip(found, shapes)]


def _tag(element):
    return str(element.tag).rpartition('}')[2]


def _seat_layer(root):
    """The seats are the filled shapes in the first layer."""
    layer = next(element for element in root if _tag(element) == 'g')
    first = next(iter(layer))
    return list(first if _tag(first) == 'g' else layer)


def _labels(root):
    """Return {number: middle of its label}. Repeats, used by insets, come later and are skipped."""
    labels = {}
    for text in root.iter():
        content = ''.join(text.itertext()).strip()
        if _tag(text) == 'text' and content.isdigit():
            x, y = map(float, re.findall(r'-?[\d.]+', text.get('transform'))[-2:])
            size = float(text.get('font-size'))
            # The position is the bottom left of the text; use its middle.
            middle = x + 0.28 * size * len(content), y - 0.36 * size
            labels.setdefault(int(content), middle)
    return labels


def _rings(element):
    if _tag(element) == 'polygon':
        numbers = [float(n) for n in re.findall(r'-?\d*\.?\d+', element.get('points'))]
        return [list(zip(numbers[::2], numbers[1::2]))]
    if _tag(element) == 'path':
        return _path_rings(element.get('d'))
    return []


def _path_rings(data):
    rings, x, y, control = [], 0, 0, None
    for command, arguments in re.findall(r'([A-Za-z])([^A-Za-z]*)', data):
        numbers = [float(n) for n in re.findall(r'-?(?:\d+\.?\d*|\.\d+)', arguments)]
        kind, relative = command.upper(), command.islower()
        size = NUMBERS_PER_COMMAND[kind]
        if kind == 'Z':
            x, y = rings[-1][0]
        for i in range(0, len(numbers), size or 1):
            part = numbers[i:i + size]
            if kind == 'H':
                points = [(part[0] + (x if relative else 0), y)]
            elif kind == 'V':
                points = [(x, part[0] + (y if relative else 0))]
            else:
                points = [(px + (x if relative else 0), py + (y if relative else 0))
                          for px, py in zip(part[::2], part[1::2])]
            if kind == 'M' and i == 0:
                rings.append([])
            if kind == 'S':
                points.insert(0, (2 * x - control[0], 2 * y - control[1]) if control else (x, y))
            if kind in 'CS':
                rings[-1] += _curve((x, y), *points)
                control = points[1]
            else:
                rings[-1].append(points[-1])
                control = None
            x, y = points[-1]
    return rings


def _curve(start, first, second, end):
    points = []
    for step in range(1, CURVE_STEPS + 1):
        t = step / CURVE_STEPS
        u = 1 - t
        points.append(tuple(
            u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d
            for a, b, c, d in zip(start, first, second, end)))
    return points


def _within(ring, box):
    return all(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in ring)


def _contains(rings, point):
    """Even-odd test, so holes count as outside."""
    x, y = point
    inside = False
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
    return inside
