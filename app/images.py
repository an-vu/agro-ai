"""The dataset images, their labels, and what's precomputed from them.

The originals in static/imgHandheld are 6000x4000 photos, too slow to use on every
request, so scripts/prepare_images.py builds two things once:

- static/imgDisplay/<name>: a JPEG at most DISPLAY_SIZE px on its longest side,
  shown in the browser and fed to the pretrained network.
- instance/cache/features.npy: each photo's 1,280-number description from the
  pretrained network (app/backbone.py), in the order listed in features.txt.
  Each session's model trains and predicts on these.

This module only depends on numpy, so the prepare script can load it without
starting Flask or TensorFlow.
"""
import csv
import os

import numpy as np

APP_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(APP_DIR)

ANNOTATIONS_PATH = os.path.join(APP_DIR, 'static', 'imgAnnotations.csv')
ORIGINALS_DIR = os.path.join(APP_DIR, 'static', 'imgHandheld')
DISPLAY_DIR = os.path.join(APP_DIR, 'static', 'imgDisplay')
CACHE_DIR = os.path.join(REPO_DIR, 'instance', 'cache')

DISPLAY_SIZE = 800
FEATURES_PATH = os.path.join(CACHE_DIR, 'features.npy')
NAMES_PATH = os.path.join(CACHE_DIR, 'features.txt')

_features = None
_index = None
_labels = None


def dataset_labels():
    """Every photo's label from the dataset: 1 (unhealthy) if experts marked a lesion on it, else 0."""
    global _labels
    if _labels is None:
        labels = {}
        with open(ANNOTATIONS_PATH, newline='') as f:
            for row in csv.DictReader(f):
                boxed = any(int(row[k]) for k in ('x1', 'y1', 'x2', 'y2'))
                labels[row['image']] = labels.get(row['image'], 0) or int(boxed)
        _labels = labels
    return _labels


def _load():
    global _features, _index
    if _features is None:
        if not (os.path.exists(FEATURES_PATH) and os.path.exists(NAMES_PATH)):
            raise RuntimeError(
                'Image features not found. Run `python scripts/prepare_images.py` once '
                'after downloading the images (see README).'
            )
        with open(NAMES_PATH) as f:
            names = f.read().split()
        _index = {name: i for i, name in enumerate(names)}
        _features = np.load(FEATURES_PATH, mmap_mode='r')
    return _features, _index


def is_known(name):
    """True if the name is one of the prepared dataset images."""
    return name in _load()[1]


def load_features(names):
    """The named photos' descriptions from the pretrained network: float32, shape (n, 1280)."""
    features, index = _load()
    return np.asarray(features[[index[name] for name in names]], dtype=np.float32)


def display_file(name):
    """The display copy's path relative to the static folder, for url_for('static', filename=...)."""
    return f'imgDisplay/{name}'


def display_path(name):
    """The display copy's path on disk."""
    return os.path.join(DISPLAY_DIR, name)
