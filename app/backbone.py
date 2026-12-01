"""The pretrained network the app's model builds on.

EfficientNetB0, trained on ImageNet's millions of everyday photos, turns a leaf
photo into a 14 by 14 grid of 1,280 features. scripts/prepare_images.py averages
each photo's grid into one 1,280-number description, once; each session's model
is a small classifier on those descriptions (app/classifier.py). Keras downloads
the weights (about 16 MB) the first time.

This module only imports Keras inside build(), so the prepare script's worker
processes can load it without starting TensorFlow.
"""
import numpy as np
from PIL import Image

# Pixels per side. Blight lesions are thin streaks, so the network sees each photo
# at twice its usual 224px: this scored 82-85% against 79% at 224px in testing.
INPUT_SIZE = 448


def build():
    """The network up to its last feature maps: (n, 448, 448, 3) in, (n, 14, 14, 1280) out."""
    import keras
    inputs = keras.Input((INPUT_SIZE, INPUT_SIZE, 3))
    base = keras.applications.EfficientNetB0(include_top=False, weights='imagenet',
                                             input_shape=(INPUT_SIZE, INPUT_SIZE, 3))
    return keras.Model(inputs, base(inputs))


def load_pixels(path):
    """A photo as the network's input: RGB, INPUT_SIZE square, 0-255 floats (EfficientNet rescales itself)."""
    with Image.open(path) as img:
        img = img.convert('RGB').resize((INPUT_SIZE, INPUT_SIZE), Image.BILINEAR)
    return np.asarray(img, dtype=np.float32)
