# -*- coding:utf-8 -*-
"""@package web
This method is responsible for the inner workings of the different web pages in this application.
"""
from flask import render_template, session, request, redirect, url_for, jsonify
from app import app, backbone, charts, classifier, reports
from app.images import dataset_labels, display_file, display_path, is_known
from flask_wtf import FlaskForm
from wtforms import RadioField, SubmitField
from wtforms.validators import DataRequired
from sklearn.model_selection import train_test_split
from functools import wraps
import os, glob, uuid, base64, cv2, numpy as np, time

class LabelForm(FlaskForm):
    choice = RadioField(u'Label', choices=[(0, u'Healthy'), (1, u'Unhealthy')], validators = [DataRequired(message='Cannot be empty')])
    submit = SubmitField('Add Label')

# Each session trains its own model (app/classifier.py), saved here (outside static/ so it can't be downloaded).
MODELS_DIR = os.path.join(app.instance_path, 'models')
MODEL_MAX_AGE = 24 * 60 * 60  # seconds; older session models are deleted

def model_path(model_id=None):
    """Path of a session's model file. Defaults to the current session."""
    return os.path.join(MODELS_DIR, f"{model_id or session['model_id']}.joblib")

def has_model():
    """True if this session has started training and its model file still exists."""
    return 'model_id' in session and os.path.exists(model_path())

def prune_old_models():
    """Delete models from sessions that were abandoned more than MODEL_MAX_AGE ago."""
    cutoff = time.time() - MODEL_MAX_AGE
    for path in glob.glob(os.path.join(MODELS_DIR, '*.joblib')) + glob.glob(os.path.join(MODELS_DIR, '*.keras')):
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

def image_url(name):
    """URL of an image's small display copy (the originals are 6000x4000)."""
    return url_for('static', filename=display_file(name))

def train_model():
    """Train this session's model and save it.

    It learns from every photo outside the test set: the dataset's label for each,
    except that the user's labels replace them for the photos they labeled and count
    more (see app/classifier.py).
    """
    labels = dataset_labels()
    pool, user = session['x_train'], session.get('x_user', [])
    names = pool + user
    targets = [labels[n] for n in pool] + [int(l) for l in session.get('y_user', [])]
    weights = [1] * len(pool) + [classifier.USER_WEIGHT] * len(user)
    model = classifier.train(names, targets, weights)
    classifier.save(model, model_path())
    return model

def finish_round():
    """Train on the round's labels, record how the model now does on the test photos,
    and save the round's report (app/reports.py).

    Runs once per round, when the last label is submitted, so reloading the
    results page never trains again.
    """
    model = train_model()
    probs = classifier.unhealthy_probability(model, session['x_test'])
    report = reports.build(probs, session['x_test'], session['y_test'],
                           session['x_user'], session['y_user'], dataset_labels())
    session['history'] = session.get('history', []) + [report['accuracy']]
    session['last_round'] = {'accuracy': report['accuracy'], 'matrix': report['matrix']}
    report.update(round=len(session['history']), chart=accuracy_chart(), model_id=session['model_id'])
    reports.save(report, model_path())

def accuracy_chart():
    """Accuracy before the user's labels, then after each of the last 7 rounds, as
    (bar label, title, percent) for the bar chart."""
    history = session.get('history', [])
    rounds = [(str(i + 1), f'Round {i + 1}', value) for i, value in enumerate(history)][-7:]
    bars = [('Start', 'Before your labels', session['baseline'])] if 'baseline' in session else []
    return [(label, title, float(value.rstrip('%'))) for label, title, value in bars + rounds]

def next_batch():
    """Pick the next images to label and remove them from the unlabeled pool.

    The model scores every photo the user hasn't labeled, and they label the ones
    it's least sure about (prediction closest to 0.5). This is uncertainty
    sampling, a simple form of active learning: labels go where they teach the most.
    """
    x_train = session['x_train']
    probs = classifier.unhealthy_probability(classifier.load(model_path()), x_train)
    batch = [x_train[i] for i in np.argsort(np.abs(probs - 0.5))[:BATCH_SIZE]]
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

    # step 1 - hold out a random tenth of the photos to test the model on. The rest
    # are the pool the user labels from.
    labels = dataset_labels()
    names = sorted(labels)
    session['x_train'], session['x_test'], _, session['y_test'] = train_test_split(
        names, [labels[n] for n in names], test_size=0.1, random_state=int(time.time()))

    # step 2 - start this session's model from the dataset's labels, and note its
    # accuracy as the chart's first bar, from before any of the user's labels
    os.makedirs(MODELS_DIR, exist_ok=True)
    prune_old_models()
    reports.prune()
    session['model_id'] = uuid.uuid4().hex
    model = train_model()
    session['baseline'] = f"{classifier.accuracy(model, session['x_test'], session['y_test']) * 100:.1f}%"

    hero = [(image_url(name), label) for name, label in HERO_PHOTOS]
    return render_template('index.html', hero=hero, batch_size=BATCH_SIZE, last_report=reports.load())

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
            finish_round()

            return redirect(url_for('intermediate'))

        return redirect(url_for('label'))

    # update counter and current image for display
    curr_idx = session['counter']
    curr_img = session['form_images'][curr_idx]
    img_path = image_url(curr_img)

    # labels so far, counting this round's answers
    so_far = session.get('y_user', []) + session['form_labels'][:curr_idx]

    return render_template('label.html', form=form, img_path=img_path, curr_idx=curr_idx+1,
                           total=len(session['form_images']), round_num=len(session.get('history', [])) + 1,
                           so_far_healthy=sum(str(l) == '0' for l in so_far),
                           so_far_unhealthy=sum(str(l) == '1' for l in so_far))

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
                           matrix=session['last_round']['matrix'], round_num=len(session['history']),
                           chart=accuracy_chart(), num_test=len(session['x_test']),
                           healthy=healthy, unhealthy=unhealthy)

@app.route("/final.html", methods=["GET"])
@requires_session
def final():
    """
    Shows the model's predictions on the held-out test photos, and its accuracy
    on them. No extra training happens here.
    """
    model = classifier.load(model_path())
    x_test, y_test = session['x_test'], session['y_test']
    probs = classifier.unhealthy_probability(model, x_test)
    preds = (probs >= 0.5).astype(int)

    # Each prediction as (image URL, how sure the model is of the class it picked)
    predicted_healthy, predicted_unhealthy = [], []
    for img_name, pred, prob in zip(x_test, preds, probs):
        if pred == 0:
            predicted_healthy.append((image_url(img_name), f'{(1 - prob) * 100:.0f}%'))
        else:
            predicted_unhealthy.append((image_url(img_name), f'{prob * 100:.0f}%'))

    # Pull user-labeled data (empty if they skipped straight here from home)
    user_data = list(zip(session.get('x_user', []), session.get('y_user', [])))
    num_healthy = sum(str(label) == '0' for _, label in user_data)
    recent = [(image_url(img), 'healthy' if str(label) == '0' else 'unhealthy') for img, label in user_data[-4:]]

    # Accuracy: the share of test images the model labels correctly
    accuracy = float((preds == np.asarray(y_test)).mean())

    return render_template('final.html', accuracy=f'{accuracy * 100:.1f}%', num_test=len(x_test),
                           num_dataset=len(session['x_train']), num_labels=len(user_data), num_healthy=num_healthy,
                           num_unhealthy=len(user_data) - num_healthy, recent=recent, chart=accuracy_chart(),
                           predicted_healthy=predicted_healthy, predicted_unhealthy=predicted_unhealthy,
                           matrix=reports.right_and_wrong(y_test, preds), has_report='history' in session)

@app.route('/report')
def report():
    """This browser's latest report, saved at the end of its last round (app/reports.py).

    It opens from the home page too, after the session has started over, so it
    reads only the saved report, never the session's model.
    """
    saved = reports.load()
    if saved is None:
        return redirect(url_for('home'))

    # Whether the report is on the session in progress, which sets where its buttons go
    live = has_model() and saved['model_id'] == session['model_id']
    mistakes = [(image_url(m['name']), m['said'], m['sure']) for m in saved['mistakes']]
    disagreements = [(image_url(d['name']), d['yours'], d['dataset']) for d in saved['disagreements']]
    featured = saved['featured'] and {'url': image_url(saved['featured']['name']), 'sure': saved['featured']['sure']}

    return render_template('report.html', report=saved, live=live, mistakes=mistakes,
                           disagreements=disagreements, featured=featured,
                           accuracy_line=charts.accuracy_line(saved['chart']), roc=charts.roc_line(saved['roc']))

_network = None

def network():
    """The pretrained network, loaded the first time a heatmap is asked for."""
    global _network
    if _network is None:
        _network = backbone.build()
    return _network

@app.route('/gradcam', methods=['POST'])
def gradcam():
    data = request.get_json(silent=True) or {}

    # The report page asks for its saved model's heatmap; the results page, the session's
    if data.get('source') == 'report':
        model_file = reports.model_file()
        if not model_file:
            return jsonify({'error': 'No saved report. Finish a round of labels first.'}), 400
    elif has_model():
        model_file = model_path()
    else:
        return jsonify({'error': 'No training session. Start again from the home page.'}), 400

    imgName = data.get('image_path', '').split('/')[-1]
    if not is_known(imgName):
        return jsonify({'error': 'Unknown image.'}), 400
    imgPath = display_path(imgName)

    # The network's feature grid for this photo, weighted by the model. It's returned
    # inline rather than saved to static/, so two sessions looking at the same image
    # never overwrite each other's heatmap.
    feature_maps = network().predict(backbone.load_pixels(imgPath)[None], verbose=0)[0]
    hmpArr = classifier.heatmap(classifier.load(model_file), feature_maps).astype(np.float32)
    return jsonify({'gradcam_url': overlay_heatmap(imgPath, hmpArr)})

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