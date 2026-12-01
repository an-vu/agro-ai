# -*- coding:utf-8 -*-
"""@package web
This method is responsible for the inner workings of the different web pages in this application.
"""
from flask import render_template, session, request, redirect, url_for, jsonify
from app import app
from flask_wtf import FlaskForm
from wtforms import RadioField, SubmitField
from wtforms.validators import DataRequired
from sklearn.model_selection import train_test_split
from PIL import Image
from functools import wraps
import os, glob, uuid, base64, random, cv2, pandas as pd, numpy as np, time, keras, tensorflow as tf

class LabelForm(FlaskForm):
    choice = RadioField(u'Label', choices=[(0, u'Healthy'), (1, u'Unhealthy')], validators = [DataRequired(message='Cannot be empty')])
    submit = SubmitField('Add Label')

# Each session trains its own model, saved here (outside static/ so it can't be downloaded).
MODELS_DIR = os.path.join(app.instance_path, 'models')
MODEL_MAX_AGE = 24 * 60 * 60  # seconds; older session models are deleted
tf.config.run_functions_eagerly(True)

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

BATCH_SIZE = 10   # images per round of labeling
POOL_SIZE = 200   # unlabeled images the model scores when picking the next round

def load_images(names):
    """Load dataset images as model input: float32, shape (n, 256, 256, 3), scaled to 0-1."""
    folder = os.path.join(os.path.dirname(__file__), 'static', 'imgHandheld')
    return np.array([
        np.array(Image.open(os.path.join(folder, name)).convert('RGB').resize((256, 256)), dtype=np.float32) / 255.0
        for name in names
    ])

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
        probs = model.predict(load_images(pool), verbose=0).flatten()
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
    x = keras.layers.BatchNormalization()(x)
    x = keras.layers.MaxPooling2D((2, 2))(x)
    x = keras.layers.Conv2D(64, (3, 3), activation='relu', padding='same')(x)
    x = keras.layers.BatchNormalization()(x)
    x = keras.layers.MaxPooling2D((2, 2))(x)
    x = keras.layers.Conv2D(128, (3, 3), activation='relu', padding='same')(x)
    x = keras.layers.BatchNormalization()(x)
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

    return render_template('index.html')

@app.route('/about')
def about():
    return render_template('about.html')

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

        # after 10 labels, clear cookies, store inputs in x_user and y_user
        if session['counter'] >= len(session['form_images']):
            session['x_user'] += (session.pop('form_images', None))
            session['y_user'] += (session.pop('form_labels', None))
            session.pop('counter', None)

            return redirect(url_for('intermediate'))

        return redirect(url_for('label'))

    # update counter and current image for display
    curr_idx = session['counter']
    curr_img = session['form_images'][curr_idx]
    img_path = url_for('static', filename=f'imgHandheld/{curr_img}')

    return render_template('label.html', form=form, img_path=img_path, curr_idx=curr_idx+1)

@app.route("/intermediate.html",methods=['GET'])
@requires_session
def intermediate():
    """
    Operates the intermediate(intermediate.html) web page.
    """
    # nothing to train on until the user finishes a round of labels
    if not session.get('x_user'):
        return redirect(url_for('label'))

    # step 1 - preprocess data
    x_user = session['x_user']
    y_user = session['y_user']
    x_user_maps = []

    x_test = session['x_test']
    y_test = session['y_test']
    x_test_maps = []
    
    for imgName in x_user:
        imgPath = os.path.join(os.path.dirname(__file__), 'static', 'imgHandheld', imgName)

        # Open image, convert to RGB, resize to 256x256
        img = Image.open(imgPath).convert('RGB').resize((256, 256))

        # Convert to NumPy array and normalize (0-255 -> 0-1)
        imgArr = np.array(img, dtype=np.float32) / 255.0
        x_user_maps.append(imgArr)

    x_user = np.array(x_user_maps)
    y_user = np.array(y_user).astype(np.float32).reshape(-1, 1)

    for imgName in x_test:
        imgPath = os.path.join(os.path.dirname(__file__), 'static', 'imgHandheld', imgName)

        # Open image, convert to RGB, resize to 256x256
        img = Image.open(imgPath).convert('RGB').resize((256, 256))

        # Convert to NumPy array and normalize (0-255 -> 0-1)
        imgArr = np.array(img, dtype=np.float32) / 255.0
        x_test_maps.append(imgArr)

    test_x = np.array(x_test_maps)
    test_y = np.array(y_test).astype(np.int32).reshape(-1, 1)

    # step 2 - load, compile, and feed model
    model = keras.models.load_model(model_path())
    model.compile(optimizer='adam', loss='binary_crossentropy', metrics=['accuracy'])
    
    model.fit(x_user, y_user, epochs=1, batch_size=len(x_user), verbose=1)

    loss, accuracy = model.evaluate(test_x, test_y, verbose=0)
    loss = f'{loss * 100:.2f}'
    accuracy = f'{accuracy * 100:.2f}'

    model.save(model_path())

    # step 3 - sort user inputs to display on intermediate
    userInput = list(zip(session['x_user'][-10:], session['y_user'][-10:]))
    userH, userU = [], []

    for img, label in userInput:
        if label in '0':
            userH.append(url_for('static', filename=f'imgHandheld/{img}'))
        elif label in '1':
            userU.append(url_for('static', filename=f'imgHandheld/{img}'))

    return render_template('intermediate.html', accuracy=accuracy, loss=loss, userH=userH, lenH=len(userH), userU=userU, lenU=len(userU))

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

    x_test_arr = load_images(x_test)
    y_test_arr = np.array(y_test).astype(np.int32).reshape(-1, 1)

    # Predict probabilities
    probs = model.predict(x_test_arr).flatten()
    preds = (probs > 0.5).astype(int)

    # Separate image URLs and confidence per predicted label
    modelH, modelU = [], []
    probArrH, probArrU = [], []

    for img_name, pred, prob in zip(x_test, preds, probs):
        if pred == 0:
            modelH.append(url_for('static', filename=f'imgHandheld/{img_name}'))
            probArrH.append(f'{(1 - prob) * 100:.2f}%')
        else:
            modelU.append(url_for('static', filename=f'imgHandheld/{img_name}'))
            probArrU.append(f'{prob * 100:.2f}%')

    # Calculate percentages
    total = len(x_test)
    lenMH = len(modelH)
    lenMU = len(modelU)
    percentH = f'{(lenMH / total) * 100:.2f}%' if total else '0%'
    percentU = f'{(lenMU / total) * 100:.2f}%' if total else '0%'

    # Pull user-labeled data (empty if they skipped straight here from home)
    user_data = list(zip(session.get('x_user', []), session.get('y_user', [])))
    userH = [url_for('static', filename=f'imgHandheld/{img}') for img, label in user_data if str(label) == '0']
    userU = [url_for('static', filename=f'imgHandheld/{img}') for img, label in user_data if str(label) == '1']
    lenUH = len(userH)
    lenUU = len(userU)

    # Evaluate to get confidence/accuracy
    loss, accuracy = model.evaluate(x_test_arr, y_test_arr, verbose=0)
    confidence = f'{accuracy * 100:.2f}%'

    return render_template('final.html', confidence=confidence, num_labels=len(user_data), userH=userH, userU=userU, lenUH=lenUH,
                           lenUU=lenUU, modelH=modelH, modelU=modelU, lenMH=lenMH, lenMU=lenMU,
                           percentH=percentH, percentU=percentU, probArrH=probArrH, probArrU=probArrU)

@app.route('/gradcam', methods=['POST'])
def gradcam():
    if not has_model():
        return jsonify({'error': 'No training session. Start again from the home page.'}), 400

    imgName = request.json.get('image_path').split('/')[-1]
    imgPath = os.path.join(os.path.dirname(__file__), 'static', 'imgHandheld', imgName)

    # Preprocess image
    img = Image.open(imgPath).convert('RGB').resize((256, 256))
    imgArr = np.expand_dims(np.array(img, dtype=np.float32) / 255.0, axis=0)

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