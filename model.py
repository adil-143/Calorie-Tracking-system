# model.py
from ultralytics import YOLO

_model = None

def load_model(weights_path='yolov8n.pt'):
    global _model
    if _model is None:
        _model = YOLO(weights_path)   # will auto-download if not present
    return _model

def detect_image(image_path, conf=0.25, imgsz=640):
    """
    Returns best detection dict: {'name': class_name, 'conf': float, 'box': [x1,y1,x2,y2]}
    or None if nothing detected.
    """
    model = load_model()
    results = model(image_path, imgsz=imgsz, conf=conf)
    best = None
    for r in results:
        boxes = r.boxes
        if boxes is None or len(boxes) == 0:
            continue
        for box in boxes:
            conf_score = float(box.conf[0])
            cls = int(box.cls[0])
            name = model.names.get(cls, str(cls))
            xyxy = [float(x) for x in box.xyxy[0].tolist()]
            if (best is None) or (conf_score > best['conf']):
                best = {'name': name, 'conf': conf_score, 'box': xyxy}
    return best
