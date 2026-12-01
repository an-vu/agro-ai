# -*- coding:utf-8 -*-
"""@package web
This method is responsible for the inner workings of the different web pages in this application.
"""
from flask import render_template, session, request, redirect, url_for, jsonify
from app import app
from app.images import DISPLAY_DIR, display_file, is_known, load_batch
from flask_wtf import FlaskForm
from wtforms import RadioField, SubmitField
from wtforms.validators import DataRequired
from sklearn.model_selection import train_test_split
from functools import wraps
import os, glob, uuid, base64, random, cv2, pandas as pd, numpy as np, time, keras, tensorflow as tf

class LabelForm(FlaskForm):
    choice = RadioField(u'Label', choices=[(0, u'Healthy'), (1, u'Unhealthy')], validators = [DataRequired(message='Cannot be empty')])
    submit = SubmitField('Add Label')

# Each session trains its own model, saved here (outside static/ so it can't be downloaded).
MODELS_DIR = os.path.join(app.instance_path, 'models')
MODEL_MAX_AGE = 24 * 60 * 60  # seconds; older session models are deleted

def model_path(model_id=None):
    """Path of a session's model file. Defaults to the current session."""
    return os.path.join(MODELS_DIR, f"{model_id or session['model_id']}.keras")

def has_model():
    """True if this session has started training and its model file still exists."""
    return 'model_id' in session and os.path.exists(model_path())

def prune_old_models():
    """Delete models from sessions that were abandoned more than MODEL_MAX_AGE ago."""
    cutoff = time.time() - MODEL_MAX_AGE
    for path in glob.glob(os.path.join(MODELS_DIR, '*.keras')):
        try:
            if os.path.getmtime(path) < cutoff:
                os.remove(path)
        except FileNotFoundError:
            pass

# Dataset photos shown on the home page, with their labels from the dataset
HERO_PHOTOS = [
    ('DSC05205.JPG', 'healthy'),
    ('DSC06953.JPG', 'unhealthy'),
    ('DSC03128.JPG', 'unhealthy'),
    ('IMG_6700.Jpeg', 'healthy'),
]

BATCH_SIZE = 10   # images per round of labeling
POOL_SIZE = 200   # unlabeled images the model scores when picking the next round

# With only a few dozen labels, one pass teaches the model almost nothing, and
# BatchNorm's default momentum (0.99) leaves its prediction-time statistics near
# their starting values, so every image gets the same ~51% score. Several passes
# per round and a faster momentum let the labels show up in the predictions.
EPOCHS_PER_ROUND = 10
BN_MOMENTUM = 0.9

def image_url(name):
    """URL of an image's small display copy (the originals are 6000x4000)."""
    return url_for('static', filename=display_file(name))

def train_on_user_labels():
    """Train this session's model on every label the user has given, then measure it.

    Runs once per round, when the last label is submitted, so reloading the
    results page never trains again.
    """
    x_user = load_batch(session['x_user'])
    y_user = np.array(session['y_user']).astype(np.float32).reshape(-1, 1)
    test_x = load_batch(session['x_test'])
    test_y = np.array(session['y_test']).astype(np.int32).reshape(-1, 1)

    model = keras.models.load_model(model_path())
    model.compile(optimizer='adam', loss='binary_crossentropy', metrics=['accuracy'])
    # Weight the classes equally, so a round with more unhealthy labels doesn't
    # teach the model to call everything unhealthy.
    n_unhealthy = int(y_user.sum())
    n_healthy = len(y_user) - n_unhealthy
    class_weight = None
    if n_healthy and n_unhealthy:
        class_weight = {0: len(y_user) / (2 * n_healthy), 1: len(y_user) / (2 * n_unhealthy)}

    model.fit(x_user, y_user, epochs=EPOCHS_PER_ROUND, batch_size=BATCH_SIZE, class_weight=class_weight, verbose=0)
    loss, accuracy = model.evaluate(test_x, test_y, verbose=0)
    model.save(model_path())

    session['last_round'] = {'accuracy': f'{accuracy * 100:.1f}%', 'loss': f'{loss:.3f}'}
    session['history'] = session.get('history', []) + [session['last_round']['accuracy']]

def next_batch():
    """Pick the next images to label and remove them from the unlabeled pool.

    The first round is random, because the model hasn't learned anything yet. After
    that, the model scores a random sample of unlabeled images, and the user labels
    the ones it's least sure about (prediction closest to 0.5). This is uncertainty
    sampling, a simple form of active learning: labels go where they teach the most.
    """
    x_train = session['x_train']
    if not session.get('x_user'):
        batch = x_train[-BATCH_SIZE:]  # x_train is already shuffled
    else:
        pool = random.sample(x_train, min(POOL_SIZE, len(x_train)))
        model = keras.models.load_model(model_path())
        probs = model.predict(load_batch(pool), verbose=0).flatten()
        least_sure = np.argsort(np.abs(probs - 0.5))[:BATCH_SIZE]
        batch = [pool[i] for i in least_sure]
    chosen = set(batch)
    session['x_train'] = [name for name in x_train if name not in chosen]
    return batch

def requires_session(view):
    """Send visitors without a training session to the home page, which starts one."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not has_model():
            return redirect(url_for('home'))
        return view(*args, **kwargs)
    return wrapped

@app.route("/", methods=['GET'])
@app.route("/index.html",methods=['GET'])
def home():
    """
    Operates the root (/) and index(index.html) web pages.
    """
    # wipe cookies, and this session's old model if it had one
    old_model_id = session.get('model_id')
    session.clear()
    if old_model_id and os.path.exists(model_path(old_model_id)):
        os.remove(model_path(old_model_id))

    # step 1 - preprocess csv, get labels, randomize data
    path = os.path.join(os.path.dirname(__file__), 'static', 'imgAnnotations.csv')
    df = pd.read_csv(path, index_col=0)
    images = []
    labels = []
    prev = None

    for index, row in df.iterrows():        
        if index == prev:
            continue
        prev = index
        images.append(index)
        if all(row.iloc[:4] == 0):
            labels.append(0)
        else:
            labels.append(1)

    # x_train is the unlabeled pool the user labels from; its dataset labels aren't used.
    # The test set keeps its dataset labels so the model's accuracy can be measured.
    session['x_train'], session['x_test'], _, session['y_test'] = train_test_split(images, labels, test_size=0.1, random_state=int(time.time()))

    # step 2 - create model, compile model, save bare model to static
    inputLayer = keras.Input(shape=(256, 256, 3), name='input_layer')
    x = keras.layers.Conv2D(32, (3, 3), activation='relu', padding='same')(inputLayer)
    x = keras.layers.BatchNormalization(momentum=BN_MOMENTUM)(x)
    x = keras.layers.MaxPooling2D((2, 2))(x)
    x = keras.layers.Conv2D(64, (3, 3), activation='relu', padding='same')(x)
    x = keras.layers.BatchNormalization(momentum=BN_MOMENTUM)(x)
    x = keras.layers.MaxPooling2D((2, 2))(x)
    x = keras.layers.Conv2D(128, (3, 3), activation='relu', padding='same')(x)
    x = keras.layers.BatchNormalization(momentum=BN_MOMENTUM)(x)
    x = keras.layers.MaxPooling2D((2, 2))(x)
    x = keras.layers.Conv2D(128, (3, 3), activation='relu', padding='same', name="attention_layer")(x)
    x = keras.layers.GlobalAveragePooling2D()(x)
    x = keras.layers.Dense(128, activation='relu')(x)
    x = keras.layers.Dropout(0.5)(x)
    output = keras.layers.Dense(1, activation='sigmoid')(x)

    model = keras.Model(inputs=inputLayer, outputs=output)
    model.compile(optimizer='adam', loss='binary_crossentropy', metrics=['accuracy'])

    os.makedirs(MODELS_DIR, exist_ok=True)
    prune_old_models()
    session['model_id'] = uuid.uuid4().hex
    model.save(model_path())

    hero = [(image_url(name), label) for name, label in HERO_PHOTOS]
    return render_template('index.html', hero=hero, batch_size=BATCH_SIZE)

@app.route('/about')
def about():
    photos = [(image_url(name), label) for name, label in HERO_PHOTOS[:2]]
    return render_template('about.html', photos=photos)

@app.route("/label.html", methods=['GET', 'POST'])
@requires_session
def label():
    """
    Operates the label(label.html) web page.
    Initializes session data if needed and handles labeling logic.
    """
    # step 1 - the requires_session check makes sure the user started at home
    form = LabelForm()

    # step 2 - start a new round of labels if one isn't in progress
    if 'form_images' not in session or 'form_labels' not in session:
        if not session['x_train']:
            return redirect(url_for('final'))  # every image has been labeled
        if 'x_user' not in session or 'y_user' not in session:
            session['x_user'] = []
            session['y_user'] = []
        batch = next_batch()
        session['form_images'] = batch
        session['form_labels'] = [None] * len(batch)
        session['counter'] = 0

    # step 3 - collect user inputs through form handling
    if form.validate_on_submit():
        # store user's label for current image
        curr_idx = session['counter']
        session['form_labels'][curr_idx] = (form.choice.data)
        session['counter'] += 1

        # after 10 labels, clear cookies, store inputs in x_user and y_user, and train
        if session['counter'] >= len(session['form_images']):
            session['x_user'] += (session.pop('form_images', None))
            session['y_user'] += (session.pop('form_labels', None))
            session.pop('counter', None)
            train_on_user_labels()

            return redirect(url_for('intermediate'))

        return redirect(url_for('label'))

    # update counter and current image for display
    curr_idx = session['counter']
    curr_img = session['form_images'][curr_idx]
    img_path = image_url(curr_img)

    return render_template('label.html', form=form, img_path=img_path, curr_idx=curr_idx+1,
                           total=len(session['form_images']))

@app.route("/intermediate.html",methods=['GET'])
@requires_session
def intermediate():
    """
    Operates the intermediate(intermediate.html) web page: the results of the round
    the user just finished. Training already happened when they submitted the last label.
    """
    # nothing to show until the user finishes a round of labels
    if 'last_round' not in session:
        return redirect(url_for('label'))

    # sort the last round's labels to display on intermediate
    last_round = list(zip(session['x_user'][-BATCH_SIZE:], session['y_user'][-BATCH_SIZE:]))
    healthy = [image_url(img) for img, label in last_round if str(label) == '0']
    unhealthy = [image_url(img) for img, label in last_round if str(label) == '1']

    return render_template('intermediate.html', accuracy=session['last_round']['accuracy'],
                           loss=session['last_round']['loss'], history=session['history'],
                           num_test=len(session['x_test']), healthy=healthy, unhealthy=unhealthy)

@app.route("/final.html", methods=["GET"])
@requires_session
def final():
    """
    Shows what the model learned from the user's labels alone: its predictions on
    the held-out test images, and its accuracy on them. No extra training happens here.
    """
    # Load the model as the user's labels left it
    model = keras.models.load_model(model_path())

    # Load test image names and labels
    x_test = session['x_test']
    y_test = session['y_test']

    x_test_arr = load_batch(x_test)
    y_test_arr = np.array(y_test).astype(np.int32).reshape(-1, 1)

    # Predict probabilities
    probs = model.predict(x_test_arr, verbose=0).flatten()
    preds = (probs > 0.5).astype(int)

    # Each prediction as (image URL, how sure the model is of the class it picked)
    predicted_healthy, predicted_unhealthy = [], []
    for img_name, pred, prob in zip(x_test, preds, probs):
        if pred == 0:
            predicted_healthy.append((image_url(img_name), f'{(1 - prob) * 100:.0f}%'))
        else:
            predicted_unhealthy.append((image_url(img_name), f'{prob * 100:.0f}%'))

    # Pull user-labeled data (empty if they skipped straight here from home)
    user_data = list(zip(session.get('x_user', []), session.get('y_user', [])))
    labeled_healthy = [image_url(img) for img, label in user_data if str(label) == '0']
    labeled_unhealthy = [image_url(img) for img, label in user_data if str(label) == '1']

    # Accuracy: the share of test images the model labels correctly
    loss, accuracy = model.evaluate(x_test_arr, y_test_arr, verbose=0)

    return render_template('final.html', accuracy=f'{accuracy * 100:.1f}%', num_test=len(x_test),
                           num_labels=len(user_data),
                           predicted_healthy=predicted_healthy, predicted_unhealthy=predicted_unhealthy,
                           labeled_healthy=labeled_healthy, labeled_unhealthy=labeled_unhealthy)

@app.route('/gradcam', methods=['POST'])
def gradcam():
    if not has_model():
        return jsonify({'error': 'No training session. Start again from the home page.'}), 400

    imgName = (request.get_json(silent=True) or {}).get('image_path', '').split('/')[-1]
    if not is_known(imgName):
        return jsonify({'error': 'Unknown image.'}), 400
    imgPath = os.path.join(DISPLAY_DIR, imgName)
    imgArr = load_batch([imgName])

    # Load this session's model
    model = keras.models.load_model(model_path())

    # Generate heatmap. It's returned inline rather than saved to static/, so two
    # sessions looking at the same image never overwrite each other's heatmap.
    hmpArr = make_gradcam_heatmap(imgArr, model)
    return jsonify({'gradcam_url': overlay_heatmap(imgPath, hmpArr)})

def make_gradcam_heatmap(imgArr, model):
    """Grad-CAM heatmap for whichever class the model predicts for this image.

    The model has one sigmoid output: the probability that the leaf is unhealthy.
    For an image it calls healthy, the heatmap explains the healthy score (1 - p)
    instead, so it shows what made the model say "healthy".
    """
    # Create model mapping input -> attention layer + output
    grad_model = keras.models.Model(
        inputs=model.input,
        outputs=[model.get_layer("attention_layer").output, model.output]
    )

    with tf.GradientTape() as tape:
        last_conv_layer_output, preds = grad_model(imgArr)
        unhealthy = preds[:, 0]
        score = unhealthy if float(unhealthy[0]) >= 0.5 else 1 - unhealthy

    # Compute gradients
    grads = tape.gradient(score, last_conv_layer_output)
    pooled_grads = tf.reduce_mean(grads, axis=(0, 1, 2))

    # Weight the channels by importance
    last_conv_layer_output = last_conv_layer_output[0]
    heatmap = last_conv_layer_output @ pooled_grads[..., tf.newaxis]
    heatmap = tf.squeeze(heatmap)

    # Keep only regions that support the prediction, scaled to 0-1. If none do,
    # the heatmap stays all zero instead of dividing by zero.
    heatmap = tf.maximum(heatmap, 0)
    peak = tf.math.reduce_max(heatmap)
    if peak > 0:
        heatmap = heatmap / peak
    return heatmap.numpy()

def overlay_heatmap(imgPath, hmpArr, alpha=0.4, max_side=800):
    """Blend the heatmap over the image and return it as a JPEG data URL."""
    img = cv2.imread(imgPath)
    scale = max_side / max(img.shape[:2])
    if scale < 1:
        img = cv2.resize(img, (round(img.shape[1] * scale), round(img.shape[0] * scale)), interpolation=cv2.INTER_AREA)

    hmpArr = cv2.resize(hmpArr, (img.shape[1], img.shape[0]))
    hmpArr = np.uint8(255 * hmpArr)
    hmpColor = cv2.applyColorMap(hmpArr, cv2.COLORMAP_JET)
    hmpOverlay = cv2.addWeighted(img, 1 - alpha, hmpColor, alpha, 0)

    ok, jpeg = cv2.imencode('.jpg', hmpOverlay, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return 'data:image/jpeg;base64,' + base64.b64encode(jpeg.tobytes()).decode('ascii')