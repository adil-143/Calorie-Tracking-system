# app.py (corrected)
import os
import re
import json
import uuid
import datetime
import sqlite3
import requests
import pytesseract
from PIL import Image
from dotenv import load_dotenv
from flask import Flask, request, jsonify, send_from_directory, url_for

# load .env if present
load_dotenv()

# Local model wrapper
from model import detect_image   # ensure model.py exists and works

# ---------- CONFIG ----------
BASE_DIR = os.getcwd()
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

DB_PATH = os.path.join(BASE_DIR, 'data.db')
FOOD_DB_PATH = os.path.join(BASE_DIR, 'food_db.json')

# Nutritionix credentials (use env variables)
NUTRITIONIX_APP_ID = os.getenv('NUTRITIONIX_APP_ID', '').strip()
NUTRITIONIX_APP_KEY = os.getenv('NUTRITIONIX_APP_KEY', '').strip()
CALORIE_API_URL = "https://trackapi.nutritionix.com/v2/natural/nutrients"

# Tesseract: pick from env or default Windows path (or linux path)
DEFAULT_TESSERACT_WIN = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
DEFAULT_TESSERACT_UNIX = "/usr/bin/tesseract"
if os.name == 'nt':
    TESSERACT_CMD = os.getenv('TESSERACT_CMD', DEFAULT_TESSERACT_WIN)
else:
    TESSERACT_CMD = os.getenv('TESSERACT_CMD', DEFAULT_TESSERACT_UNIX)

pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

# Load local food DB if exists
if os.path.exists(FOOD_DB_PATH):
    with open(FOOD_DB_PATH, 'r', encoding='utf-8') as f:
        FOOD_DB = json.load(f)
else:
    FOOD_DB = {}

app = Flask(__name__, static_folder='static', static_url_path='')


# ---------------- Helpers ----------------
def sanitize_text(s: str) -> str:
    if not s:
        return ''
    s = s.strip()
    s = re.sub(r'[^A-Za-z0-9\s\-\&]', ' ', s)  # keep letters, numbers, hyphen, ampersand
    s = re.sub(r'\s+', ' ', s)
    return s.strip().lower()


def pick_best_ocr_line(raw_text: str) -> str:
    if not raw_text:
        return None
    lines = [l.strip() for l in raw_text.splitlines() if l.strip()]
    if not lines:
        return None
    # choose longest line that contains letters
    candidates = [sanitize_text(l) for l in lines if re.search(r'[A-Za-z]', l)]
    candidates = [c for c in candidates if len(c) >= 3]
    if not candidates:
        return None
    candidates.sort(key=lambda x: len(x), reverse=True)
    # return first up to 4 words
    return " ".join(candidates[0].split()[:4])


def ocr_food_name(image_path: str) -> str:
    try:
        img = Image.open(image_path).convert("RGB")
        raw = pytesseract.image_to_string(img, lang='eng')
        best = pick_best_ocr_line(raw)
        if best:
            print("OCR best:", best)
            return best
        return None
    except Exception as e:
        print("OCR error:", e)
        return None


def get_calories_from_nutritionix(query: str, timeout: int = 10):
    """Query Nutritionix natural/nutrients endpoint. Returns dict or None."""
    if not (NUTRITIONIX_APP_ID and NUTRITIONIX_APP_KEY):
        print("Nutritionix credentials missing; set env NUTRITIONIX_APP_ID and NUTRITIONIX_APP_KEY")
        return None

    headers = {
        "x-app-id": NUTRITIONIX_APP_ID,
        "x-app-key": NUTRITIONIX_APP_KEY,
        "Content-Type": "application/json"
    }
    payload = {"query": query}
    try:
        resp = requests.post(CALORIE_API_URL, headers=headers, json=payload, timeout=timeout)
    except Exception as e:
        print("Nutritionix request exception:", e)
        return None

    if resp.status_code != 200:
        print("Nutritionix API error:", resp.status_code, resp.text)
        return None

    data = resp.json()
    if "foods" in data and len(data["foods"]) > 0:
        food = data["foods"][0]
        total_cal = food.get("nf_calories", 0)  # calories for returned serving
        serving_g = food.get("serving_weight_grams") or food.get("serving_weight_g") or None

        if serving_g and serving_g > 0:
            kcal_per_100g = round(total_cal * 100.0 / serving_g, 2)
            portion_g = serving_g
        else:
            kcal_per_100g = None
            portion_g = None

        return {
            "api_query": query,
            "kcal_per_100g": kcal_per_100g,
            "portion_g": portion_g,
            "calories": round(total_cal, 2)
        }
    return None


# ---------------- Routes ----------------
@app.route('/')
def index():
    return app.send_static_file('index.html')


@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


@app.route('/detect', methods=['POST'])
def detect():
    if 'image' not in request.files:
        return jsonify({'error': 'no image file in request (field name "image")'}), 400

    file = request.files['image']
    if file.filename == '':
        return jsonify({'error': 'empty filename'}), 400

    ext = os.path.splitext(file.filename)[1] or '.jpg'
    fname = f"{uuid.uuid4().hex}{ext}"
    save_path = os.path.join(UPLOAD_FOLDER, fname)
    file.save(save_path)
    print("Saved image to:", save_path)

    # Run YOLO detection
    try:
        det = detect_image(save_path, conf=0.25)
    except Exception as e:
        print("Model detect error:", e)
        return jsonify({'error': 'model error', 'detail': str(e)}), 500

    # If no detection, try OCR directly
    if not det:
        print("No detection from model — trying OCR fallback")
        ocr_text = ocr_food_name(save_path)
        if ocr_text:
            api_data = get_calories_from_nutritionix(ocr_text)
            return jsonify({
                "food": None,
                "detected": None,
                "ocr_text": ocr_text,
                "api_data": api_data,
                "source": "nutritionix(ocr)"
            }), 200
        return jsonify({'food': None, 'message': 'No object detected'}), 200

    detected_label = det.get('name', '').lower()
    result = {
        'food': detected_label,
        'conf': det.get('conf'),
        'box': det.get('box'),
        'image_url': url_for('uploaded_file', filename=fname)
    }

    # If detected label exists in local DB, return local calories
    if detected_label in FOOD_DB:
        entry = FOOD_DB[detected_label]
        kcal100 = entry.get('kcal_per_100g')
        portion = entry.get('default_portion_g', 100)
        calories = round(kcal100 * portion / 100.0, 2) if kcal100 is not None else None
        result.update({
            'kcal_per_100g': kcal100,
            'portion_g': portion,
            'calories': calories,
            'source': 'local_db'
        })
        return jsonify(result), 200

    # Fallback 1: OCR the image (useful for packaged products)
    ocr_text = ocr_food_name(save_path)
    if ocr_text:
        print("OCR text for fallback:", ocr_text)
        api_data = get_calories_from_nutritionix(ocr_text)
        if api_data:
            result.update(api_data)
            result['source'] = 'nutritionix(ocr)'
            result['ocr_text'] = ocr_text
            return jsonify(result), 200

    # Fallback 2: try Nutritionix using the detected label directly
    api_data = get_calories_from_nutritionix(detected_label)
    if api_data:
        result.update(api_data)
        result['source'] = 'nutritionix(detected_label)'
        return jsonify(result), 200

    # Nothing found
    result.update({'kcal_per_100g': None, 'portion_g': None, 'calories': None, 'source': 'unknown'})
    return jsonify(result), 200


@app.route('/consume', methods=['POST'])
def consume():
    data = request.json
    if not data:
        return jsonify({'error': 'JSON expected'}), 400

    user_id = int(data.get('user_id', 1))
    food_name = data.get('food_name')
    calories = float(data.get('calories', 0))
    weight_g = float(data.get('weight_g', 0))
    timestamp = datetime.datetime.utcnow().isoformat()

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        INSERT INTO consumption_logs (user_id, food_name, calories, weight_g, timestamp)
        VALUES (?,?,?,?,?)
    ''', (user_id, food_name, calories, weight_g, timestamp))
    conn.commit()
    conn.close()

    # return today's total
    today = datetime.date.today().isoformat()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT SUM(calories) FROM consumption_logs WHERE user_id=? AND date(timestamp)=?", (user_id, today))
    total = c.fetchone()[0] or 0
    conn.close()

    return jsonify({'status': 'ok', 'today_total': total}), 200


@app.route('/logs', methods=['GET'])
def logs():
    user_id = int(request.args.get('user_id', 1))
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, food_name, calories, weight_g, timestamp FROM consumption_logs WHERE user_id=? ORDER BY timestamp DESC LIMIT 100", (user_id,))
    rows = c.fetchall()
    conn.close()
    logs = [{'id': r[0], 'food_name': r[1], 'calories': r[2], 'weight_g': r[3], 'timestamp': r[4]} for r in rows]
    return jsonify({'logs': logs}), 200


if __name__ == '__main__':
    print("Tesseract cmd:", pytesseract.pytesseract.tesseract_cmd)
    print("Nutritionix credentials present:", bool(NUTRITIONIX_APP_ID and NUTRITIONIX_APP_KEY))
    app.run(debug=True)
