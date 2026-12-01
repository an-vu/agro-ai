"""Each session's model: a logistic regression on the pretrained network's features.

A session starts with a model trained on the dataset's labels for every photo
outside the held-out test set. After each round it retrains on the same photos,
with the user's labels replacing the dataset's for the photos they labeled and
counting USER_WEIGHT times as much, so their answers move the model.
"""
import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.images import load_features

USER_WEIGHT = 5
C = 0.1  # how loosely the model fits; lower generalizes better with 1,280 features


def train(names, labels, weights):
    """Fit a model on the named photos. labels are 0 (healthy) or 1 (unhealthy)."""
    model = make_pipeline(StandardScaler(), LogisticRegression(C=C, class_weight='balanced', max_iter=3000))
    model.fit(load_features(names), np.asarray(labels), logisticregression__sample_weight=np.asarray(weights))
    return model


def unhealthy_probability(model, names):
    """Each named photo's probability of being unhealthy."""
    return model.predict_proba(load_features(names))[:, 1]


def evaluate(model, names, labels):
    """Accuracy (0 to 1) and log loss on the named photos."""
    probs = unhealthy_probability(model, names)
    labels = np.asarray(labels)
    return float(((probs >= 0.5) == labels).mean()), float(log_loss(labels, probs, labels=[0, 1]))


def heatmap(model, feature_maps):
    """Where the model looked: each spot's share in the prediction, scaled 0 to 1.

    feature_maps is the network's (14, 14, 1280) grid for one photo. The model
    scores the grid's average, so each spot's score is its own features times the
    model's weights. For a "healthy" prediction the signs flip, so the map shows
    what made it say healthy. With a linear model on averaged features, this is
    exactly what Grad-CAM computes.
    """
    scaler, regression = model.named_steps['standardscaler'], model.named_steps['logisticregression']
    weights = regression.coef_[0] / scaler.scale_
    spot_scores = feature_maps @ weights
    average = feature_maps.mean(axis=(0, 1))
    unhealthy = regression.predict_proba(scaler.transform(average[None]))[0, 1] >= 0.5
    spot_scores = np.maximum(spot_scores if unhealthy else -spot_scores, 0)
    peak = spot_scores.max()
    return spot_scores / peak if peak > 0 else spot_scores


save = joblib.dump
load = joblib.load
