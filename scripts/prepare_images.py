#!/usr/bin/env python3
"""Build what Scarecrow AI needs from the downloaded photos. Run once after downloading them.

    python scripts/prepare_images.py

Reads every image listed in app/static/imgAnnotations.csv from app/static/imgHandheld/,
writes the display copies, then runs the pretrained network over each one and saves
the features described in app/images.py. The first run downloads the network's
weights (about 16 MB). Safe to re-run; it rebuilds everything.
"""
import csv
import importlib.util
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image

APP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app')


def load_module(name):
    """Load one module from app/ on its own. Importing it through the app package would
    run app/__init__.py, which starts Flask and TensorFlow in every worker process."""
    spec = importlib.util.spec_from_file_location(f'scarecrow_{name}', os.path.join(APP_DIR, f'{name}.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


images = load_module('images')
backbone = load_module('backbone')


def dataset_names():
    with open(images.ANNOTATIONS_PATH, newline='') as f:
        return sorted({row['image'] for row in csv.DictReader(f)})


def make_display_copy(name):
    """Write one photo's display copy, at most DISPLAY_SIZE px on its longest side."""
    with Image.open(os.path.join(images.ORIGINALS_DIR, name)) as img:
        # Let the JPEG decoder skip detail we don't need. Much faster than a full decode.
        img.draft('RGB', (images.DISPLAY_SIZE, images.DISPLAY_SIZE))
        img = img.convert('RGB')
    img.thumbnail((images.DISPLAY_SIZE, images.DISPLAY_SIZE))
    img.save(images.display_path(name), 'JPEG', quality=85)


def main():
    names = dataset_names()
    missing = [n for n in names if not os.path.exists(os.path.join(images.ORIGINALS_DIR, n))]
    if missing:
        print(f'{len(missing)} of {len(names)} images are missing from {images.ORIGINALS_DIR}, '
              f'for example {missing[0]}. Download the full image set first (see README).')
        return 1

    os.makedirs(images.DISPLAY_DIR, exist_ok=True)
    os.makedirs(images.CACHE_DIR, exist_ok=True)

    start = time.time()
    with ProcessPoolExecutor() as pool:
        for i, _ in enumerate(pool.map(make_display_copy, names, chunksize=8), 1):
            if i % 400 == 0 or i == len(names):
                print(f'Display copies: {i}/{len(names)} ({time.time() - start:.0f}s)', flush=True)

    # Each photo's description: the network's 14 by 14 grid of features, averaged
    network = backbone.build()
    features = []
    for i in range(0, len(names), 16):
        batch = np.stack([backbone.load_pixels(images.display_path(n)) for n in names[i:i + 16]])
        features.append(network.predict(batch, verbose=0).mean(axis=(1, 2)))
        done = min(i + 16, len(names))
        if done % 400 < 16 or done == len(names):
            print(f'Features: {done}/{len(names)} ({time.time() - start:.0f}s)', flush=True)

    # Write to temporary files first so a crash never leaves a half-written cache behind.
    tmp_features = images.FEATURES_PATH + '.tmp.npy'
    tmp_names = images.NAMES_PATH + '.tmp'
    np.save(tmp_features, np.concatenate(features).astype(np.float32))
    with open(tmp_names, 'w') as f:
        f.write('\n'.join(names) + '\n')
    os.replace(tmp_features, images.FEATURES_PATH)
    os.replace(tmp_names, images.NAMES_PATH)

    # The cache from before the pretrained network, if this checkout still has it
    for old in ('images_256.npy', 'images_256.txt'):
        old_path = os.path.join(images.CACHE_DIR, old)
        if os.path.exists(old_path):
            os.remove(old_path)

    print(f'Done in {time.time() - start:.0f}s. Display copies in {images.DISPLAY_DIR}, '
          f'features in {images.CACHE_DIR}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
