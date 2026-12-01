#!/usr/bin/env python3
"""Build the sample report: what the Report button shows until a browser finishes its first round.

    python scripts/build_sample_report.py

Runs a whole session through the app's own pipeline: the test split from SEED, the
model trained on the dataset's labels, then ROUNDS rounds of the photos the model is
least sure about. The simulated user gives each photo the dataset's label, except
the one per round the model leans furthest against the dataset on, where they side
with the model. Writes the report and a copy of its model to app/sample_report/.
Run it again after changing the model or what a report holds.
"""
import json
import os
import sys

import numpy as np
from sklearn.model_selection import train_test_split

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from app import classifier, reports  # noqa: E402
from app.images import dataset_labels  # noqa: E402
from app.routes import BATCH_SIZE  # noqa: E402

SEED = 8  # the test split, chosen from the first 80 for a report that reads well
ROUNDS = 4


def train(labels, pool, user, user_labels):
    """Train as the app does (routes.train_model): the dataset's labels for the pool,
    the user's for the photos they labeled, which count more."""
    targets = [labels[n] for n in pool] + [int(l) for l in user_labels]
    weights = [1] * len(pool) + [classifier.USER_WEIGHT] * len(user)
    return classifier.train(pool + user, targets, weights)


def main():
    labels = dataset_labels()
    names = sorted(labels)
    pool, x_test, _, y_test = train_test_split(names, [labels[n] for n in names], test_size=0.1, random_state=SEED)

    model = train(labels, pool, [], [])
    chart = [['Start', 'Before your labels', round(classifier.accuracy(model, x_test, y_test) * 100, 1)]]
    x_user, y_user = [], []

    for round_num in range(1, ROUNDS + 1):
        # The batch: the photos the model is least sure about, as in routes.next_batch
        probs = classifier.unhealthy_probability(model, pool)
        order = np.argsort(np.abs(probs - 0.5))[:BATCH_SIZE]
        batch = [pool[i] for i in order]
        leans_against = [(probs[i] - 0.5) * (1 if labels[pool[i]] == 0 else -1) for i in order]
        disagree = batch[int(np.argmax(leans_against))]

        pool = [n for n in pool if n not in set(batch)]
        x_user += batch
        y_user += [str(1 - labels[n] if n == disagree else labels[n]) for n in batch]
        model = train(labels, pool, x_user, y_user)
        chart.append([str(round_num), f'Round {round_num}', round(classifier.accuracy(model, x_test, y_test) * 100, 1)])

    report = reports.build(classifier.unhealthy_probability(model, x_test), x_test, y_test, x_user, y_user, labels)
    report.update(round=ROUNDS, chart=chart, model_id='sample')

    os.makedirs(reports.SAMPLE_DIR, exist_ok=True)
    classifier.save(model, reports.SAMPLE_MODEL)
    with open(reports.SAMPLE_REPORT, 'w') as f:
        json.dump(report, f)
    print(f"Wrote the sample report to {reports.SAMPLE_DIR}: {report['accuracy']} accurate after "
          f"{ROUNDS} rounds, {len(report['mistakes'])} mistakes, AUC {report['auc']}.")


if __name__ == '__main__':
    main()
