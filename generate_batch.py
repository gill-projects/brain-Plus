import glob
import json
import os
import random
import re

# ==========================================
# CONFIGURATION
# ==========================================
BATCH_SIZE = 500
PREFIX = os.environ.get("PREFIX", "M").strip().upper()
CATEGORY_ID = os.environ.get("CATEGORY_ID", "math_logic").strip()

EXISTING_FILES_PATTERNS = ["*.json", "*.txt"]
HISTORY_FILE = "seen_questions.json"


def is_valid_quiz_dict(data: dict) -> bool:
    """Checks if a dictionary matches the quiz questions structure."""
    if not data:
        return False
    checked = 0
    for val in data.values():
        if isinstance(val, dict) and "question" in val and "options" in val:
            checked += 1
            if checked >= 1:
                return True
    return False


def is_valid_answers_dict(data: dict) -> bool:
    """Checks if a dictionary matches the answer-keys structure (ID -> a/b/c/d)."""
    if not data:
        return False
    valid_choices = {"a", "b", "c", "d"}
    sample = list(data.values())[:20]
    return all(isinstance(v, str) and v.lower() in valid_choices for v in sample)


def scan_all_existing_data(target_prefix: str):
    """
    Scans only valid quiz & answer-key files across ALL letter prefixes
    (M, I, J, G, H, S, etc.):
    1. Tracks every existing ID so nothing is ever overwritten.
    2. Tracks the highest number per prefix to auto-increment cleanly.
    3. Collects all existing question texts to prevent duplicates.
    """
    max_num_by_prefix = {}
    existing_ids = set()
    seen_questions = set()

    # Matches any letter prefix followed by digits (e.g., M301, G12, S400, I99)
    generic_id_pattern = re.compile(r"^([A-Za-z]+)(\d+)$")

    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                hist = json.load(f)
                if isinstance(hist, list):
                    seen_questions.update(hist)
        except Exception:
            pass

    files = set()
    for pat in EXISTING_FILES_PATTERNS:
        files.update(glob.glob(pat))

    for file_path in sorted(files):
        if file_path == HISTORY_FILE:
            continue
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                continue

            is_quiz = is_valid_quiz_dict(data)
            is_answers = is_valid_answers_dict(data)

            # Skip unrelated JSON files that do not match quiz or answer-key format
            if not is_quiz and not is_answers:
                continue

            for key, val in data.items():
                key_str = str(key).strip()
                existing_ids.add(key_str.upper())

                match = generic_id_pattern.match(key_str)
                if match:
                    p_str = match.group(1).upper()
                    num = int(match.group(2))
                    if num > max_num_by_prefix.get(p_str, 0):
                        max_num_by_prefix[p_str] = num

                if is_quiz and isinstance(val, dict) and "question" in val:
                    cat = val.get("categoryId", CATEGORY_ID)
                    seen_questions.add(f"{cat}::{val['question'].strip()}")
                    seen_questions.add(f"ANY::{val['question'].strip()}")
        except Exception:
            continue

    next_start = max_num_by_prefix.get(target_prefix, 0) + 1
    return next_start, existing_ids, seen_questions, max_num_by_prefix


def save_seen_questions(path: str, seen: set) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sorted(list(seen)), f, ensure_ascii=False, indent=2)


def localize_units_ur(text: str) -> str:
    return text.replace(" cm²", " مربع سینٹی میٹر").replace(" cm", " سینٹی میٹر")


def build_candidate_problem(rng: random.Random, category_id: str):
    kind = rng.choice([
        "add", "sub", "mul", "div",
        "square", "cube", "perimeter", "area",
        "linear_add", "linear_mul", "percent", "mean",
        "hours_to_min", "seq_add", "seq_mul"
    ])

    if kind == "add":
        a = rng.randint(10, 450)
        b = rng.randint(5, 350)
        ans = a + b
        q_en = f"What is {a} + {b}?"
        q_ur = f"{a} + {b} کا جواب کیا ہے؟"
        correct_en = str(ans)
        correct_ur = str(ans)
        distractors = [str(ans + rng.choice([-10, -2, -1, 1, 2, 10, 12])),
                       str(abs(a - b)),
                       str(ans + 5)]

    elif kind == "sub":
        b = rng.randint(5, 150)
        ans = rng.randint(10, 300)
        a = ans + b
        q_en = f"What is {a} − {b}?"
        q_ur = f"{a} − {b} کا جواب کیا ہے؟"
        correct_en = str(ans)
        correct_ur = str(ans)
        distractors = [str(ans + b), str(ans + 2), str(max(1, ans - 3))]

    elif kind == "mul":
        a = rng.randint(4, 30)
        b = rng.randint(4, 25)
        ans = a * b
        q_en = f"What is {a} × {b}?"
        q_ur = f"{a} × {b} کا جواب کیا ہے؟"
        correct_en = str(ans)
        correct_ur = str(ans)
        distractors = [str(a + b), str(ans + a), str(max(1, ans - b))]

    elif kind == "div":
        b = rng.randint(2, 18)
        ans = rng.randint(5, 60)
        a = ans * b
        q_en = f"What is {a} ÷ {b}?"
        q_ur = f"{a} ÷ {b} کا جواب کیا ہے؟"
        correct_en = str(ans)
        correct_ur = str(ans)
        distractors = [str(a * b), str(ans + 1), str(max(1, ans - 1))]

    elif kind == "square":
        n = rng.randint(2, 30)
        ans = n * n
        q_en = f"What is the square of {n}?"
        q_ur = f"{n} کا مربع (Square) کیا ہے؟"
        correct_en = str(ans)
        correct_ur = str(ans)
        distractors = [str(n * 2), str(ans + n), str(max(1, ans - 1))]

    elif kind == "cube":
        n = rng.randint(2, 15)
        ans = n ** 3
        q_en = f"What is the cube of {n}?"
        q_ur = f"{n} کا مکعب (Cube) کیا ہے؟"
        correct_en = str(ans)
        correct_ur = str(ans)
        distractors = [str(n * n), str(n * 3), str(ans + n)]

    elif kind == "perimeter":
        side = rng.randint(3, 60)
        ans = 4 * side
        q_en = f"What is the perimeter of a square with side {side} cm?"
        q_ur = f"{side} cm ضلع والے مربع کا محیط (Perimeter) کیا ہے؟"
        correct_en = f"{ans} cm"
        correct_ur = f"{ans} سینٹی میٹر"
        distractors_num = [side * side, side * 2, ans + side]
        distractors = [f"{x} cm" for x in distractors_num]

    elif kind == "area":
        length = rng.randint(4, 35)
        width = rng.randint(3, 30)
        ans = length * width
        q_en = f"What is the area of a rectangle {length} cm long and {width} cm wide?"
        q_ur = f"{length} cm لمبے اور {width} cm چوڑے مستطیل کا رقبہ (Area) کیا ہے؟"
        correct_en = f"{ans} cm²"
        correct_ur = f"{ans} مربع سینٹی میٹر"
        distractors_num = [2 * (length + width), length + width, ans * 2]
        distractors = [f"{x} cm²" for x in distractors_num]

    elif kind == "linear_add":
        b = rng.randint(3, 45)
        x_val = rng.randint(2, 55)
        total = x_val + b
        q_en = f"If x + {b} = {total}, what is x?"
        q_ur = f"اگر x + {b} = {total} ہو تو x کی قیمت کیا ہے؟"
        correct_en = str(x_val)
        correct_ur = str(x_val)
        distractors = [str(total + b), str(x_val + 1), str(max(1, x_val - 1))]

    elif kind == "linear_mul":
        a = rng.randint(2, 15)
        x_val = rng.randint(2, 25)
        total = a * x_val
        q_en = f"If {a}x = {total}, what is x?"
        q_ur = f"اگر {a}x = {total} ہو تو x کی قیمت کیا ہے؟"
        correct_en = str(x_val)
        correct_ur = str(x_val)
        distractors = [str(total * a), str(x_val + 1), str(max(1, x_val - 1))]

    elif kind == "percent":
        pct = rng.choice([10, 20, 25, 50])
        base = rng.randint(2, 40) * (100 // pct)
        ans = (base * pct) // 100
        q_en = f"What is {pct}% of {base}?"
        q_ur = f"{base} کا {pct} فیصد کیا ہے؟"
        correct_en = str(ans)
        correct_ur = str(ans)
        distractors = [str(ans + 5), str(max(1, ans - 5)), str(base // 2)]

    elif kind == "mean":
        step = rng.randint(1, 10)
        start = rng.randint(2, 40)
        nums = [start, start + step, start + 2 * step]
        ans = nums[1]
        q_en = f"What is the mean of {nums[0]}, {nums[1]} and {nums[2]}?"
        q_ur = f"{nums[0]}, {nums[1]} اور {nums[2]} کا اوسط (Mean) کیا ہے؟"
        correct_en = str(ans)
        correct_ur = str(ans)
        distractors = [str(sum(nums)), str(ans + 1), str(max(1, ans - 1))]

    elif kind == "hours_to_min":
        hours = rng.choice([1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5, 5.5, 6, 6.5, 7])
        ans = int(hours * 60)
        q_en = f"How many minutes are in {hours} hours?"
        q_ur = f"{hours} گھنٹوں میں کتنے منٹ ہوتے ہیں؟"
        correct_en = str(ans)
        correct_ur = str(ans)
        distractors = [str(ans + 60), str(max(30, ans - 30)), str(int(hours * 100))]

    elif kind == "seq_add":
        start = rng.randint(2, 40)
        diff = rng.randint(2, 15)
        seq = [start + i * diff for i in range(4)]
        ans = start + 4 * diff
        seq_str = ", ".join(str(x) for x in seq)
        q_en = f"What is the next number: {seq_str}, ...?"
        q_ur = f"اگلا نمبر کیا ہے: {seq_str}, ..."
        correct_en = str(ans)
        correct_ur = str(ans)
        distractors = [str(ans + diff), str(max(1, ans - 1)), str(ans + 2)]

    else:  # seq_mul
        start = rng.randint(2, 10)
        ratio = rng.choice([2, 3])
        seq = [start * (ratio ** i) for i in range(4)]
        ans = start * (ratio ** 4)
        seq_str = ", ".join(str(x) for x in seq)
        q_en = f"What is the next number: {seq_str}, ...?"
        q_ur = f"اگلا نمبر کیا ہے: {seq_str}, ..."
        correct_en = str(ans)
        correct_ur = str(ans)
        distractors = [str(ans * ratio), str(ans + ratio), str(max(1, ans - ratio))]

    clean_distractors_en = []
    for d in distractors:
        if d != correct_en and d not in clean_distractors_en:
            clean_distractors_en.append(d)

    fallback_num = 1
    while len(clean_distractors_en) < 3:
        cand = str(fallback_num * 7)
        if cand != correct_en and cand not in clean_distractors_en:
            clean_distractors_en.append(cand)
        fallback_num += 1

    all_en = [correct_en] + clean_distractors_en[:3]
    rng.shuffle(all_en)

    letters = ["a", "b", "c", "d"]
    options_en = {letters[i]: all_en[i] for i in range(4)}

    distractors_ur = [localize_units_ur(x) for x in clean_distractors_en[:3]]
    ur_map_pool = {correct_en: correct_ur}
    for orig_d, loc_d in zip(clean_distractors_en[:3], distractors_ur):
        ur_map_pool[orig_d] = loc_d

    options_ur = {
        letters[i]: ur_map_pool.get(all_en[i], localize_units_ur(all_en[i]))
        for i in range(4)
    }

    correct_letter = next(k for k, v in options_en.items() if v == correct_en)

    q_obj = {
        "categoryId": category_id,
        "isActive": True,
        "options": options_en,
        "question": q_en,
        "question_ur": q_ur,
        "options_ur": options_ur
    }

    return q_en.strip(), q_obj, correct_letter


def generate_batch() -> None:
    start_number, existing_ids, seen_questions, max_by_prefix = scan_all_existing_data(PREFIX)
    print(f"Detected highest existing IDs by prefix: {max_by_prefix}")

    rng = random.Random()
    questions_out = {}
    answers_out = {}

    created = 0
    attempts = 0
    max_attempts = BATCH_SIZE * 80
    current_num = start_number
    first_assigned_id = None
    last_assigned_id = None

    while created < BATCH_SIZE and attempts < max_attempts:
        attempts += 1
        q_text, q_obj, correct_letter = build_candidate_problem(rng, CATEGORY_ID)

        cat_key = f"{CATEGORY_ID}::{q_text}"
        any_key = f"ANY::{q_text}"
        if cat_key in seen_questions or any_key in seen_questions:
            continue

        # Find next guaranteed-unused ID
        while f"{PREFIX}{current_num}" in existing_ids:
            current_num += 1

        item_id = f"{PREFIX}{current_num}"
        existing_ids.add(item_id)
        seen_questions.add(cat_key)
        seen_questions.add(any_key)

        if first_assigned_id is None:
            first_assigned_id = item_id
        last_assigned_id = item_id

        questions_out[item_id] = q_obj
        answers_out[item_id] = correct_letter

        created += 1
        current_num += 1

    q_filename = f"batch_{first_assigned_id}_to_{last_assigned_id}_questions.json"
    a_filename = f"batch_{first_assigned_id}_to_{last_assigned_id}_answers.json"

    with open(q_filename, "w", encoding="utf-8") as f:
        json.dump(questions_out, f, ensure_ascii=False, indent=2)

    with open(a_filename, "w", encoding="utf-8") as f:
        json.dump(answers_out, f, ensure_ascii=False, indent=2)

    save_seen_questions(HISTORY_FILE, seen_questions)

    print(f"Created {created} unique items: {q_filename} and {a_filename}")


if __name__ == "__main__":
    generate_batch()
