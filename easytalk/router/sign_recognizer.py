"""Qo'l holatini (imo) aniqlash: mediapipe Hands + oddiy qoidalar.

DIQQAT: bu to'liq imo-ishora tili tarjimoni emas. Kamera rasmidan qo'l
barmoqlari holatini aniqlab, quyidagi oddiy imolarni taniydi. Haqiqiy
imo-ishora tili uchun o'qitilgan model kerak.
"""
import math
import threading
from collections import Counter, deque
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np

from logger import get_logger

log = get_logger("sign")

# Alifbo (A-Z, G', O') ishonchi shundan past bo'lsa harf qaytarilmaydi
LETTER_MIN_CONFIDENCE = 0.5

# Landmark indekslari (mediapipe Hands)
WRIST = 0
THUMB_IP, THUMB_TIP = 3, 4
PINKY_MCP = 17
FINGERS = {  # nom: (PIP, TIP)
    "index": (6, 8),
    "middle": (10, 12),
    "ring": (14, 16),
    "pinky": (18, 20),
}

# (bosh barmoq, ko'rsatkich, o'rta, nomsiz, jimjiloq) -> so'z
GESTURES = {
    (1, 1, 1, 1, 1): "salom",       # ochiq kaft
    (0, 0, 0, 0, 0): "yo'q",        # musht
    (1, 0, 0, 0, 0): "yaxshi",      # bosh barmoq tepaga
    (0, 1, 0, 0, 0): "bir",
    (0, 1, 1, 0, 0): "ikki",
    (0, 1, 1, 1, 0): "uch",
    (0, 1, 1, 1, 1): "to'rt",
}

Point = Tuple[float, float]

NO_MEDIAPIPE_MSG = (
    "Kamera orqali qo'l tanish uchun mediapipe kerak, u bu Pythonda o'rnatilmagan "
    "(Python 3.11 yoki 3.12 va `pip install -r requirements.txt` kerak)"
)


class SignUnavailable(Exception):
    """mediapipe o'rnatilmagan: qo'l tanish ishlamaydi, qolgan funksiyalar ishlayveradi."""


def _import_mediapipe():
    try:
        import mediapipe as mp  # kech import: server tezroq ishga tushadi
    except ImportError as e:
        raise SignUnavailable(NO_MEDIAPIPE_MSG) from e
    if not hasattr(mp, "solutions"):
        raise SignUnavailable(NO_MEDIAPIPE_MSG)
    return mp


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def fingers_state(pts: Sequence[Point]) -> Tuple[int, int, int, int, int]:
    """Har barmoq ochiqmi (1) yoki yumilganmi (0). Qo'l yo'nalishiga bog'liq emas."""
    wrist = pts[WRIST]
    # Bosh barmoq: uchi jimjiloq asosidan uzoqlashgan bo'lsa ochiq
    thumb = int(_dist(pts[THUMB_TIP], pts[PINKY_MCP]) > _dist(pts[THUMB_IP], pts[PINKY_MCP]) * 1.15)
    others = []
    for pip, tip in FINGERS.values():
        # Barmoq uchi bilak (wrist)dan PIP bo'g'imiga qaraganda uzoqroq bo'lsa ochiq
        others.append(int(_dist(pts[tip], wrist) > _dist(pts[pip], wrist) * 1.05))
    return (thumb, *others)


def classify(pts: Sequence[Point]) -> Optional[str]:
    return GESTURES.get(fingers_state(pts))


_hands = None
_lock = threading.Lock()


def _get_hands():
    global _hands
    if _hands is None:
        mp = _import_mediapipe()

        _hands = mp.solutions.hands.Hands(
            static_image_mode=True, max_num_hands=1, min_detection_confidence=0.5
        )
    return _hands


def _decode(raw: bytes) -> np.ndarray:
    arr = np.frombuffer(raw, dtype=np.uint8)
    image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Rasmni o'qib bo'lmadi")
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def classify_letter(pts: Sequence[Point]) -> Optional[Tuple[str, float]]:
    """O'zbek alifbosi harfi (uzbek-sign-language ma'lumoti bilan o'qitilgan model).
    Model yoki scikit-learn bo'lmasa None qaytaradi (qolgan imolar ishlayveradi)."""
    try:
        from sign_lang.dataset import predict_letter

        res = predict_letter(pts)
    except Exception:
        log.exception("alifbo modeli ishlamadi")
        return None
    if res is None or res[1] < LETTER_MIN_CONFIDENCE:
        return None
    return res


def _result_from(results) -> dict:
    if not results.multi_hand_landmarks:
        return {"recognized_sign": None, "hand_found": False, "fingers": None, "letter": None, "letter_confidence": None}
    landmarks: List[Point] = [(p.x, p.y) for p in results.multi_hand_landmarks[0].landmark]
    state = fingers_state(landmarks)
    letter = classify_letter(landmarks)
    return {
        "recognized_sign": GESTURES.get(state),
        "hand_found": True,
        "fingers": {"thumb": state[0], "index": state[1], "middle": state[2], "ring": state[3], "pinky": state[4]},
        "letter": letter[0] if letter else None,
        "letter_confidence": round(letter[1], 3) if letter else None,
    }


def extract_landmarks(raw: bytes) -> Optional[List[Point]]:
    """Rasmdagi birinchi qo'lning 21 ta landmarki (namuna yig'ish uchun). Qo'l yo'q bo'lsa None."""
    rgb = _decode(raw)
    with _lock:
        results = _get_hands().process(rgb)
    if not results.multi_hand_landmarks:
        return None
    return [(p.x, p.y) for p in results.multi_hand_landmarks[0].landmark]


def recognize_sign_from_image(raw: bytes) -> dict:
    """Bitta rasm (REST uchun)."""
    rgb = _decode(raw)
    with _lock:  # Hands obyekti bir vaqtda bitta so'rovni qayta ishlaydi
        results = _get_hands().process(rgb)
    return _result_from(results)


class LiveSignRecognizer:
    """Jonli oqim (WebSocket) uchun: har ulanishga alohida, kadrlar ketma-ket kelganda
    qo'lni kuzatadi (tezroq) va oxirgi 5 kadr bo'yicha natijani barqarorlashtiradi,
    shunda ekranda so'z "chaqnab" turmaydi.
    """

    WINDOW = 5
    MIN_VOTES = 3

    def __init__(self):
        mp = _import_mediapipe()

        self._hands = mp.solutions.hands.Hands(
            static_image_mode=False,
            max_num_hands=1,
            model_complexity=0,  # eng tez variant
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._history: deque = deque(maxlen=self.WINDOW)
        self._letters: deque = deque(maxlen=self.WINDOW)

    @staticmethod
    def _vote(history, min_votes):
        votes = Counter(x for x in history if x)
        if votes:
            item, count = votes.most_common(1)[0]
            if count >= min_votes:
                return item
        return None

    def process(self, raw: bytes) -> dict:
        result = _result_from(self._hands.process(_decode(raw)))
        self._history.append(result["recognized_sign"])
        self._letters.append(result["letter"])
        return {
            "hand_found": result["hand_found"],
            "sign": result["recognized_sign"],
            "stable_sign": self._vote(self._history, self.MIN_VOTES),
            "fingers": result["fingers"],
            "letter": result["letter"],
            "stable_letter": self._vote(self._letters, self.MIN_VOTES),
        }

    def close(self) -> None:
        self._hands.close()
