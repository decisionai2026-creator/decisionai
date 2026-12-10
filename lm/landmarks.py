# Face landmarks (MediaPipe FaceLandmarker, 478 points) for the talking shots of the video.
import subprocess, json, numpy as np, mediapipe as mp
from mediapipe.tasks import python as mpt
from mediapipe.tasks.python import vision
SHOTS = {'worried': (6.375, 10.70, (470, 0, 790, 320), 3.0), 'heba': (10.75, 14.54, (360, 0, 780, 420), 1.6),
         'call': (21.0, 24.1, (480, 80, 960, 560), 1.4), 'happy': (26.33, 30.0, (460, 80, 820, 440), 2.0)}
import cv2
opts = vision.FaceLandmarkerOptions(base_options=mpt.BaseOptions(model_asset_path='lm/face_landmarker.task'),
                                    running_mode=vision.RunningMode.IMAGE, num_faces=1,
                                    min_face_detection_confidence=0.3, min_face_presence_confidence=0.3, min_tracking_confidence=0.3)
out = {}
for name, (a, b, (x0, y0, x1, y1), sc) in SHOTS.items():
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(a), '-to', str(b), '-i', 'lm/film.mp4', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 720, 1280, 3)
    det = vision.FaceLandmarker.create_from_options(opts); res = []
    for i, f in enumerate(frames):
        c = cv2.resize(f[y0:y1, x0:x1], None, fx=sc, fy=sc, interpolation=cv2.INTER_CUBIC); cw, ch = c.shape[1], c.shape[0]
        r = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(c)))
        res.append([[round(x0 + p.x * cw / sc, 2), round(y0 + p.y * ch / sc, 2)] for p in r.face_landmarks[0]] if r.face_landmarks else None)
    det.close(); out[name] = res
    print('RESULT', name, len(frames), sum(x is not None for x in res))
json.dump(out, open('lm/landmarks.json', 'w'))
