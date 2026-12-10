# Face landmarks (MediaPipe FaceLandmarker, 478 points) for the talking shots of the video.
import subprocess, json, numpy as np, mediapipe as mp
from mediapipe.tasks import python as mpt
from mediapipe.tasks.python import vision
SHOTS = {'worried': (6.375, 10.70), 'heba': (10.75, 14.54), 'call': (21.0, 24.1), 'happy': (26.33, 30.0)}
opts = vision.FaceLandmarkerOptions(base_options=mpt.BaseOptions(model_asset_path='lm/face_landmarker.task'),
                                    running_mode=vision.RunningMode.VIDEO, num_faces=1,
                                    min_face_detection_confidence=0.3, min_face_presence_confidence=0.3, min_tracking_confidence=0.3)
out = {}
for name, (a, b) in SHOTS.items():
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(a), '-to', str(b), '-i', 'lm/film.mp4', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 720, 1280, 3)
    det = vision.FaceLandmarker.create_from_options(opts); res = []
    for i, f in enumerate(frames):
        r = det.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(f)), int(i * 1000 / 24))
        res.append([[round(p.x * 1280, 2), round(p.y * 720, 2)] for p in r.face_landmarks[0]] if r.face_landmarks else None)
    det.close(); out[name] = res
    print(name, len(frames), sum(x is not None for x in res))
json.dump(out, open('lm/landmarks.json', 'w'))
