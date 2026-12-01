# Scarecrow

Scarecrow, a corn leaf classifier, aims to build trust among farmers in artificial intelligence by demonstrating an interactive learning system. Users will provide input to a machine learning algorithm and observe how their feedback impacts its accuracy.

---

## Project Overview

- **Core Functionality:**  
  Users will interact with a web-based interface to label images of corn as either healthy or unhealthy.

- **Machine Learning Integration:**  
  A pretrained network (EfficientNetB0) describes each photo once; each session's model is a logistic regression on those descriptions. It starts from the dataset's labels for every photo outside a held-out test set (about 84% accurate), then keeps training on the user's labels, which replace the dataset's and count five times as much. It uses active learning: each round, the model picks the photos it's least sure about for the user to label next (uncertainty sampling). After each round the app shows the model's accuracy on the held-out test photos, and the final page shows its predictions with Grad-CAM heatmaps. A report shows where it goes wrong: right and wrong calls by class, its mistakes (surest first), how sure it was, and where the user's labels differ from the dataset's. The home page links to the browser's last report, kept for 30 days, so it can be reopened without labeling again. Until a browser finishes its first round, it shows a sample report from a simulated four-round session (`python scripts/build_sample_report.py` rebuilds it).

---

## Features

- **Backend:** Flask/Redis (Python), Keras/TensorFlow Modeling  
- **Frontend:** HTML5 + Jinja2 Flask Templates, JavaScript (Fetch API)

---

## Technologies Used

- Flask (backend server)
- JavaScript Fetch API (client-server communication)
- HTML5/CSS (UI)
- Keras/TensorFlow (classification)

---

## Getting Started

### Requirements

- Python **3.10, 3.11 or 3.12** (tested on 3.11)  
  *(TensorFlow 2.16 doesn't support 3.13 or newer)*

---

### 1. Clone the repository

```bash
git clone https://github.com/an-vu/scarecrow.git
cd scarecrow
```

---

### 2. Download the Images

The images come from the public dataset [Image set for deep learning: field images of maize annotated with disease symptoms](https://osf.io/p67rz/) on OSF. The app uses its handheld set: 1,787 photos, 10.2 GB compressed. The labels (`app/static/imgAnnotations.csv`) are already in the repo. They're the dataset's `annotations_handheld.csv`.

From the repo folder:

```bash
curl -L -C - -o images_handheld.tar.gz https://files.osf.io/v1/resources/p67rz/providers/googledrive/Images/images_handheld.tar.gz
tar -xzf images_handheld.tar.gz
mv images_handheld/* app/static/imgHandheld/
rm -r images_handheld images_handheld.tar.gz
```

If the download stops partway, run the `curl` line again. `-C -` resumes where it left off.

---

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

---

### 4. Prepare the Images

The originals are 6000×4000 photos, too slow to load on every request. Run this once after downloading them. It takes under a minute, and the first run downloads the pretrained network's weights (about 16 MB):

```bash
python scripts/prepare_images.py
```

It writes small display copies to `app/static/imgDisplay/`, and each photo's features from the pretrained network to `instance/cache/`. Both are ignored by git.

---

## Redis Setup

### Windows

1. Install **Windows Subsystem for Linux (WSL)**:

   ```bash
   wsl --install
   ```
2. Open WSL terminal and complete initial setup.
3. Run the following to start Redis:

   ```bash
   sudo apt update
   sudo apt install redis-server
   sudo service redis-server start
   ```
4. Verify Redis is running:

   ```bash
   redis-cli ping
   ```
5. **Subsequent starts:**

   ```bash
   sudo service redis-server start
   ```

---

### MacOS

1. Install Redis:

   ```bash
   brew install redis
   brew services start redis
   ```
2. Verify Redis is running:

   ```bash
   redis-cli ping
   ```
3. **Subsequent starts:**

   ```bash
   brew services start redis
   ```

---

## Run the Application

1. Ensure Redis server is running.
2. Execute:

   ```bash
   python runApp.py
   ```

   For local development, `FLASK_DEBUG=1 python runApp.py` reloads on code changes and shows a debugger on errors. Never turn debug mode on for a shared server.
3. Open a browser and go to:

   ```
   http://127.0.0.1:5000
   ```

   On macOS, use `127.0.0.1`, not `localhost`. AirPlay Receiver also listens on port 5000, and `localhost` can reach it instead, which shows a blank "403 Forbidden".

### Settings

- **`SECRET_KEY`:** signs session cookies. Set it to a long random value on any shared or deployed server. If it isn't set, the app makes a random one at startup, which signs everyone out whenever it restarts.
- **`FLASK_DEBUG=1`:** debug mode, for local development only.

---

Scarecrow began as Agro AI, a CSCI 4970 capstone project.
