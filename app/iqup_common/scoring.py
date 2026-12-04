"""Жауапты тексеру, ұпай, рейтинг және деңгейлер логикасы."""
import re
import unicodedata
from difflib import SequenceMatcher

# ---------------------------------------------------------------- деңгейлер
LEVELS = [
    (0, "Жас талапкер"),
    (100, "Ізденуші"),
    (250, "Алғыр"),
    (450, "Білгір"),
    (700, "Зерделі"),
    (1000, "Ойшыл"),
    (1400, "Алаш зиялысы"),
]

DIFFICULTIES = {
    1: {"name": "Жеңіл", "mult": 0.6, "hint": "Деңгейді сақтау: ұпай аз қосылады, аз алынады"},
    2: {"name": "Орташа", "mult": 1.0, "hint": "Өз деңгейіңіз"},
    3: {"name": "Күрделі", "mult": 1.5, "hint": "Деңгейді тез көтеру: ұпай көп, тәуекел де көп"},
}

GRACE_SECONDS = 3  # желі кідірісіне арналған қосымша уақыт


def level_info(rating):
    rating = max(0, int(rating or 0))
    idx = 0
    for i, (threshold, _name) in enumerate(LEVELS):
        if rating >= threshold:
            idx = i
    current_min, name = LEVELS[idx]
    if idx + 1 < len(LEVELS):
        next_min, next_name = LEVELS[idx + 1]
        progress = round(100 * (rating - current_min) / (next_min - current_min))
    else:
        next_min, next_name, progress = None, None, 100
    return {
        "number": idx + 1, "name": name, "rating": rating, "min": current_min,
        "next_min": next_min, "next_name": next_name, "progress": progress,
        "to_next": (next_min - rating) if next_min else 0, "total": len(LEVELS),
    }


def rating_delta(score, max_score, difficulty):
    """Нәтиже 40%-дан жоғары болса рейтинг өседі, төмен болса азаяды."""
    if max_score <= 0:
        return 0
    pct = max(0.0, min(1.0, score / max_score))
    mult = DIFFICULTIES.get(difficulty, DIFFICULTIES[2])["mult"]
    return round((pct * 100 - 40) * mult)


def points_for(kind, correct, bet):
    if kind == "final" and bet:
        return 2 if correct else -1
    return 1 if correct else 0


def max_points_for(kind):
    return 2 if kind == "final" else 1


# ---------------------------------------------------------------- жауапты тексеру
_FOLD = str.maketrans({
    "ә": "а", "ғ": "г", "қ": "к", "ң": "н", "ө": "о", "ұ": "у", "ү": "у", "һ": "х",
    "і": "и", "ё": "е", "й": "и", "ъ": "", "ь": "",
})


def normalize(text):
    text = unicodedata.normalize("NFC", (text or "")).lower().strip()
    text = text.replace("ё", "е")
    text = re.sub(r"[«»\"'“”„`´’.,!?;:()\[\]{}/\\]", " ", text)
    text = re.sub(r"[-‐–—_]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def fold(text):
    """Қазақ әріптерін орыс баламасына келтіру (қ→к, ү→у ...) — пернетақта айырмашылығы үшін."""
    return normalize(text).translate(_FOLD)


def alternatives(answer):
    return [a.strip() for a in (answer or "").split("|") if a.strip()]


def check_open(user_answer, answer):
    """Ашық жауапты тексеру: баламалар, қазақ/орыс әріптері, кішкене қателер."""
    user = fold(user_answer)
    if not user:
        return False
    user_words = user.split()
    for alt in alternatives(answer):
        target = fold(alt)
        if not target:
            continue
        if user == target:
            return True
        # «эму құстары» -> «эму»: жауап ішінде дұрыс сөз тұтас кездессе (артық сөз аз болса)
        t_words = target.split()
        if len(user_words) <= len(t_words) + 2 and len(target) >= 3:
            joined = " " + user + " "
            if (" " + target + " ") in joined:
                return True
        # кішкене емле қателері
        if len(target) >= 4:
            ratio = SequenceMatcher(None, user, target).ratio()
            if ratio >= (0.9 if len(target) <= 5 else 0.84):
                return True
    return False
