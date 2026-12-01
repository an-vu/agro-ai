"""Line charts for the report, drawn as inline SVG: the geometry is worked out here
and templates/report.html draws it.

Each chart is laid out at the size of its card's content. The whole board is drawn
at one size and scaled to fit the window (main.js), so the sizes are fixed.
"""
import math


def accuracy_line(chart, width=315, height=140):
    """Accuracy by round as a line: before the user's labels, then after each round.

    chart is (label, title, percent) triples, as from routes.accuracy_chart. The
    scale runs a little past the data, in steps of 5% (10% for a wide spread),
    so small changes between rounds still show.
    """
    values = [percent for _, _, percent in chart]
    low = max(0, 5 * math.floor((min(values) - 2) / 5))
    high = min(100, 5 * math.ceil((max(values) + 2) / 5))
    step = 10 if high - low > 25 else 5
    left, right, top, bottom = 34, width - 14, 18, height - 20

    def x(i):
        return (left + right) / 2 if len(values) == 1 else left + i * (right - left) / (len(values) - 1)

    def y(value):
        return bottom - (value - low) / (high - low) * (bottom - top)

    points = [{'x': x(i), 'y': y(percent), 'label': label, 'title': title, 'value': percent}
              for i, (label, title, percent) in enumerate(chart)]
    line = 'M' + ' L'.join(f"{p['x']:.1f},{p['y']:.1f}" for p in points)
    return {
        'width': width, 'height': height, 'left': left, 'right': right, 'bottom': bottom,
        'points': points,
        'line': line,
        'area': f"{line} L{points[-1]['x']:.1f},{bottom} L{points[0]['x']:.1f},{bottom} Z",
        'grid': [{'y': y(v), 'label': f'{v}%'} for v in range(low, high + 1, step)],
    }


def roc_line(roc, size=124, inset=16):
    """The ROC curve in a square plot size px wide, inset from the left and bottom
    edges for the axis names. roc is [false alarm rate, catch rate] pairs from 0 to 1."""
    line = 'M' + ' L'.join(f'{inset + x * size:.1f},{(1 - y) * size:.1f}' for x, y in roc)
    return {
        'size': size, 'inset': inset, 'line': line,
        'area': f'{line} L{inset + size},{size} L{inset},{size} Z',
    }
