"""Reports on a session's model: how it does and where it goes wrong, saved so they can be reopened.

At the end of every round the app writes a report: the model's scores on the
test photos (accuracy, precision, recall and the ROC curve), its calls by class,
the photos it gets wrong, and the photos the user labeled differently from the
dataset. Each browser keeps only its latest report, under an id in a long-lived
cookie, with a copy of the model so the report's heatmaps still work after the
session starts over from home. Until a browser has a report of its own, it's
shown the sample report in app/sample_report/.
"""
import glob
import json
import os
import re
import shutil
import time
import uuid

import numpy as np
from flask import after_this_request, request
from sklearn.metrics import roc_auc_score, roc_curve

from app import app

REPORTS_DIR = os.path.join(app.instance_path, 'reports')
COOKIE = 'report'
MAX_AGE = 30 * 24 * 60 * 60  # seconds; how long a report and its cookie last

# Shown until a browser finishes its first round; built by scripts/build_sample_report.py
SAMPLE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sample_report')
SAMPLE_REPORT = os.path.join(SAMPLE_DIR, 'report.json')
SAMPLE_MODEL = os.path.join(SAMPLE_DIR, 'model.joblib')

CLASSES = ('healthy', 'unhealthy')


def right_and_wrong(labels, calls):
    """How many photos of each class the model called each way:
    [[healthy called healthy, healthy called unhealthy], [unhealthy called healthy, unhealthy called unhealthy]]."""
    labels, calls = np.asarray(labels), np.asarray(calls)
    return [[int(((labels == a) & (calls == c)).sum()) for c in (0, 1)] for a in (0, 1)]


def build(probs, test_names, test_labels, user_names, user_labels, dataset):
    """The report on a model, from its unhealthy probabilities on the test photos.

    "Unhealthy" is the class it's looking for: precision is the share of its
    unhealthy calls that were right, recall the share of unhealthy leaves it
    caught. dataset maps every photo to the dataset's label, to find where the
    user's labels differ from it.
    """
    labels = np.asarray(test_labels)
    calls = (probs >= 0.5).astype(int)
    sure = np.maximum(probs, 1 - probs)
    matrix = right_and_wrong(labels, calls)
    (_, false_alarms), (missed, caught) = matrix

    # The surest mistakes first: they're the most surprising
    wrong = np.flatnonzero(calls != labels)
    wrong = wrong[np.argsort(-sure[wrong])]

    # The photo shown with its heatmap: its surest right call of unhealthy, where it
    # should be looking at the lesions
    hits = np.flatnonzero((labels == 1) & (calls == 1))
    featured = hits[np.argmax(probs[hits])] if len(hits) else None

    # The ROC curve: how many unhealthy leaves it catches against how many healthy ones
    # it falsely flags, as the line between its calls moves from 1 down to 0
    both_classes = len(set(labels.tolist())) == 2
    fpr, tpr, _ = roc_curve(labels, probs) if both_classes else ([0, 1], [0, 1], None)

    return {
        'accuracy': f'{(calls == labels).mean() * 100:.1f}%',
        'precision': f'{caught / (caught + false_alarms):.2f}' if caught + false_alarms else '0.00',
        'recall': f'{caught / (caught + missed):.2f}' if caught + missed else '0.00',
        'auc': f'{roc_auc_score(labels, probs):.2f}' if both_classes else '0.50',
        'roc': [[round(float(x), 3), round(float(y), 3)] for x, y in zip(fpr, tpr)],
        'num_test': len(labels),
        'num_labels': len(user_names),
        'matrix': matrix,
        'featured': None if featured is None else {'name': test_names[featured], 'sure': f'{probs[featured] * 100:.0f}%'},
        'mistakes': [{'name': test_names[i], 'said': CLASSES[calls[i]], 'sure': f'{sure[i] * 100:.0f}%'}
                     for i in wrong],
        'disagreements': [{'name': name, 'yours': CLASSES[int(label)], 'dataset': CLASSES[dataset[name]]}
                          for name, label in zip(user_names, user_labels) if int(label) != dataset[name]],
    }


def current_id():
    """This browser's report id from its cookie, or None if it has none (or a malformed one)."""
    report_id = request.cookies.get(COOKIE, '')
    return report_id if re.fullmatch(r'[0-9a-f]{32}', report_id) else None


def _path(report_id, ext):
    return os.path.join(REPORTS_DIR, f'{report_id}.{ext}')


def save(report, model_file):
    """Save the report as this browser's latest, with a copy of its model."""
    report_id = current_id() or uuid.uuid4().hex
    os.makedirs(REPORTS_DIR, exist_ok=True)
    shutil.copyfile(model_file, _path(report_id, 'joblib'))
    with open(_path(report_id, 'json'), 'w') as f:
        json.dump(report, f)

    @after_this_request
    def remember(response):
        response.set_cookie(COOKIE, report_id, max_age=MAX_AGE, httponly=True, samesite='Lax')
        return response


def _files():
    """The report and model files of this browser's latest report, or of the sample
    report if the browser hasn't finished a round yet."""
    report_id = current_id()
    if report_id and os.path.exists(_path(report_id, 'json')):
        return _path(report_id, 'json'), _path(report_id, 'joblib')
    return SAMPLE_REPORT, SAMPLE_MODEL


def load():
    """This browser's latest report (or the sample report), or None if there's neither."""
    report_file, _ = _files()
    if not os.path.exists(report_file):
        return None
    with open(report_file) as f:
        return json.load(f)


def model_file():
    """The path of the report's model, for its heatmaps, or None."""
    _, path = _files()
    return path if os.path.exists(path) else None


def prune():
    """Delete reports nobody has saved over in MAX_AGE."""
    cutoff = time.time() - MAX_AGE
    for path in glob.glob(os.path.join(REPORTS_DIR, '*')):
        try:
            if os.path.getmtime(path) < cutoff:
                os.remove(path)
        except FileNotFoundError:
            pass
