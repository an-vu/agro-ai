"""Small, preprocessed copies of the dataset images.

The originals in static/imgHandheld are 6000x4000 photos. Decoding them on every
request is slow, so scripts/prepare_images.py builds two smaller sets once:

- static/imgDisplay/<name>: a JPEG at most DISPLAY_SIZE px on its longest side,
  shown in the browser.
- instance/cache/images_<MODEL_SIZE>.npy: every image at MODEL_SIZE x MODEL_SIZE
  as uint8, in the order listed in images_<MODEL_SIZE>.txt. The model trains and
  predicts on these.

This module only depends on numpy, so the prepare script can load it without
starting Flask or TensorFlow.
"""
import os

import numpy as np

APP_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(APP_DIR)

ANNOTATIONS_PATH = os.path.join(APP_DIR, 'static', 'imgAnnotations.csv')
ORIGINALS_DIR = os.path.join(APP_DIR, 'static', 'imgHandheld')
DISPLAY_DIR = os.path.join(APP_DIR, 'static', 'imgDisplay')
CACHE_DIR = os.path.join(REPO_DIR, 'instance', 'cache')

MODEL_SIZE = 256
DISPLAY_SIZE = 800
ARRAY_PATH = os.path.join(CACHE_DIR, f'images_{MODEL_SIZE}.npy')
NAMES_PATH = os.path.join(CACHE_DIR, f'images_{MODEL_SIZE}.txt')

_array = None
_index = None


def _load():
    global _array, _index
    if _array is None:
        if not (os.path.exists(ARRAY_PATH) and os.path.exists(NAMES_PATH)):
            raise RuntimeError(
                'Image cache not found. Run `python scripts/prepare_images.py` once '
                'after downloading the images (see README).'
            )
        with open(NAMES_PATH) as f:
            names = f.read().split()
        _index = {name: i for i, name in enumerate(names)}
        _array = np.load(ARRAY_PATH, mmap_mode='r')
    return _array, _index


def is_known(name):
    """True if the name is one of the prepared dataset images."""
    return name in _load()[1]


def load_batch(names):
    """Return the named images as float32, shape (n, MODEL_SIZE, MODEL_SIZE, 3), scaled to 0-1."""
    array, index = _load()
    rows = [index[name] for name in names]
    return array[rows].astype(np.float32) / 255.0


def display_file(name):
    """The display copy's path relative to the static folder, for url_for('static', filename=...)."""
    return f'imgDisplay/{name}'
