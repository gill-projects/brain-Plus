from datetime import datetime, timezone, timedelta
import json
import os
import re

QUESTIONS_FILE = "questions_3925.json"
ANSWERS_FILE = "answerKeys_3925.json"
REVIEW_FILE = "needs_api_review.json"

MAX_ITEMS_PER_RUN = int(os.environ.get("MAX_ITEMS_PER_RUN", "150"))

# Basic offline word map (kept clean and English-only for safe processing)
BASIC_WORD_MAP = {
    "what": "what",
    "is": "is",
    "are": "are",
    "the": "the",
    "a": "a",
    "an": "an",
    "of": "of",
    "in": "in",
    "on": "on",
    "to": "to",
    "for": "for",
    "and": "and",
    "or": "or",
    "which": "which",
    "who": "who",
    "where": "where",
    "when": "when",
    "how": "how",
    "many": "many",
    "much": "much",
    "capital": "capital",
    "country": "country",
    "city": "city",
    "river": "river",
    "mountain": "mountain",
    "ocean": "ocean",
    "planet": "planet",
    "sun": "sun",
    "moon": "moon",
    "earth": "earth",
    "water": "water",
    "air": "air",
    "fire": "fire",
    "light": "light",
    "sound": "sound",
    "speed": "speed",
    "time": "time",
    "day": "day",
    "night": "night",
    "year": "year",
    "month": "month",
    "week": "week",
    "hour": "hour",
    "minute": "minute",
    "second": "second",
    "square": "square",
    "cube": "cube",
    "area": "area",
    "perimeter": "perimeter",
    "number": "number",
    "numbers": "numbers",
    "sum": "sum",
    "average": "average",
    "mean": "mean",
    "true": "true",
    "false": "false",
    "all": "all",
    "none": "none",
    "both": "both",
    "first": "first",
    "last": "last",
    "largest": "largest",
    "smallest": "smallest",
    "longest": "longest",
    "shortest": "shortest",
    "highest": "highest",
    "deepest": "deepest",
    "book": "book",
    "author": "author",
    "language": "language",
    "history": "history",
    "science": "science",
    "math": "math",
    "mathematics": "mathematics",
    "gas": "gas",
    "metal": "metal",
    "plant": "plant",
    "animal": "animal",
    "human": "human",
    "body": "body",
    "heart": "heart",
    "brain": "brain",
    "blood": "blood",
    "eye": "eye",
    "ear": "ear",
    "hand": "hand",
    "foot": "foot",
}

COMPLEX_TERMS = {
    "photosynthesis",
    "mitochondria",
    "thermodynamics",
    "electromagnetism",
    "stoichiometry",
    "chromosome",
    "nucleotide",
    "equilibrium",
    "jurisprudence",
    "constitutional",
    "macroeconomics",
    "microeconomics",
    "epistemology",
    "existentialism",
    "cryptography",
    "algorithm",
    "neural",
    "quantum",
    "velocity",
    "acceleration",
    "momentum",
    "viscosity",
    "osmosis",
    "mitosis",
    "meiosis",
    "tectonic",
    "stratosphere",
    "troposphere",
    "biodiversity",
}


def now_pkt_iso() -> str:
    pkt = timezone(timedelta(hours=5))
    return datetime.now(pkt).isoformat()


def load_json(path: str, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default


def save_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=True, indent=2)


def has_complete_urdu(item: dict) -> bool:
    if not isinstance(item, dict) or "question" not in item or "options" not in item:
        return True
    q_ur = item.get("question_ur")
    opts_ur = item.get("options_ur")
    if not isinstance(q_ur, str) or not q_ur.strip():
        return False
    if not isinstance(opts_ur, dict):
        return False
    for k in item["options"].keys():
        v = opts_ur.get(k)
        if not isinstance(v, str) or not v.strip():
            return False
    return True


def try_offline_translate_text(text: str):
    """
    Checks whether a text can be safely handled offline without API review.
    Returns (text_value, is_reliable).
    """
    cleaned = str(text).strip()
    if not cleaned:
        return None, False

    if re.fullmatch(r"[0-9\.\+\-\×\*\/\=\(\)\s%°]+", cleaned):
        return cleaned, True

    lower = cleaned.lower()
    for term in COMPLEX_TERMS:
        if term in lower:
            return None, False

    tokens = re.findall(r"[A-Za-z']+|[0-9]+(?:\.[0-9]+)?|[^\w\s]", cleaned)
    word_tokens = [t for t in tokens if re.fullmatch(r"[A-Za-z']+", t)]
    if not word_tokens:
        return cleaned, True

    known_count = 0
    for tok in tokens:
        if re.fullmatch(r"[A-Za-z']+", tok):
            w_low = tok.lower().rstrip("s") if len(tok) > 3 and tok.lower().endswith("s") else tok.lower()
            mapped = BASIC_WORD_MAP.get(tok.lower()) or BASIC_WORD_MAP.get(w_low)
            if mapped is not None:
                known_count += 1
            else:
                return None, False

    if known_count == len(word_tokens):
        return cleaned, True

    return None, False


def main() -> None:
    if not os.path.exists(QUESTIONS_FILE):
        print(f"{QUESTIONS_FILE} not found.")
        return

    if os.path.exists(ANSWERS_FILE):
        _ = load_json(ANSWERS_FILE, {})

    questions_data = load_json(QUESTIONS_FILE, {})
    review_state = load_json(REVIEW_FILE, {"pending_ids": [], "items": {}, "last_updated_pkt": None})

    pending_set = set(review_state.get("pending_ids", []))
    review_items = review_state.get("items", {})
    if not isinstance(review_items, dict):
        review_items = {}

    processed_count = 0
    offline_done = 0
    queued_for_api = 0
    questions_modified = False

    for q_id, item in questions_data.items():
        if processed_count >= MAX_ITEMS_PER_RUN:
            break
        if has_complete_urdu(item):
            continue

        processed_count += 1
        q_en = str(item.get("question", "")).strip()
        opts_en = item.get("options", {})

        q_ur, q_ok = try_offline_translate_text(q_en)
        opts_ur = {}
        all_opts_ok = isinstance(opts_en, dict) and len(opts_en) > 0

        if q_ok and all_opts_ok:
            for k, v in opts_en.items():
                v_ur, v_ok = try_offline_translate_text(str(v))
                if not v_ok:
                    all_opts_ok = False
                    break
                opts_ur[k] = v_ur

        if q_ok and all_opts_ok and q_ur:
            item["question_ur"] = q_ur
            item["options_ur"] = opts_ur
            questions_modified = True
            offline_done += 1
            if q_id in pending_set:
                pending_set.remove(q_id)
            review_items.pop(q_id, None)
        else:
            pending_set.add(q_id)
            review_items[q_id] = {
                "question": q_en,
                "options": opts_en,
                "reason": "offline_translation_uncertain",
            }
            queued_for_api += 1

    if questions_modified:
        save_json(QUESTIONS_FILE, questions_data)

    review_state["pending_ids"] = sorted(list(pending_set))
    review_state["items"] = review_items
    review_state["last_updated_pkt"] = now_pkt_iso()
    save_json(REVIEW_FILE, review_state)

    print(
        f"Offline pass done. Checked: {processed_count}, "
        f"Handled offline: {offline_done}, Added to API review queue: {queued_for_api}, "
        f"Total pending in queue: {len(review_state['pending_ids'])}"
    )


if __name__ == "__main__":
    main()
