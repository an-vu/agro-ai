#!/usr/bin/env python3
"""Build the small image copies Agro-AI needs. Run once after downloading the images.

    python scripts/prepare_images.py

Reads every image listed in app/static/imgAnnotations.csv from app/static/imgHandheld/
and writes the display copies and the model cache described in app/images.py.
Safe to re-run; it rebuilds everything.
"""
import csv
import importlib.util
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image

# Load app/images.py on its own. Importing it as app.images would run app/__init__.py,
# which starts Flask and TensorFlow in every worker process.
_spec = importlib.util.spec_from_file_location(
    'agro_images', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app', 'images.py')
)
images = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(images)


def dataset_names():
    with open(images.ANNOTATIONS_PATH, newline='') as f:
        return sorted({row['image'] for row in csv.DictReader(f)})


def process(name):
    """Write the display copy for one image and return its model-sized pixels."""
    with Image.open(os.path.join(images.ORIGINALS_DIR, name)) as img:
        # Let the JPEG decoder skip detail we don't need. Much faster than a full decode.
        img.draft('RGB', (images.DISPLAY_SIZE, images.DISPLAY_SIZE))
        img = img.convert('RGB')

    display = img.copy()
    display.thumbnail((images.DISPLAY_SIZE, images.DISPLAY_SIZE))
    display.save(os.path.join(images.DISPLAY_DIR, name), 'JPEG', quality=85)

    small = img.resize((images.MODEL_SIZE, images.MODEL_SIZE))
    return np.asarray(small, dtype=np.uint8)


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
    arrays = []
    with ProcessPoolExecutor() as pool:
        for i, arr in enumerate(pool.map(process, names, chunksize=8), 1):
            arrays.append(arr)
            if i % 200 == 0 or i == len(names):
                print(f'{i}/{len(names)} images ({time.time() - start:.0f}s)', flush=True)

    # Write to temporary files first so a crash never leaves a half-written cache behind.
    tmp_array = images.ARRAY_PATH + '.tmp.npy'
    tmp_names = images.NAMES_PATH + '.tmp'
    np.save(tmp_array, np.stack(arrays))
    with open(tmp_names, 'w') as f:
        f.write('\n'.join(names) + '\n')
    os.replace(tmp_array, images.ARRAY_PATH)
    os.replace(tmp_names, images.NAMES_PATH)

    print(f'Done. Display copies in {images.DISPLAY_DIR}, model cache in {images.CACHE_DIR}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
