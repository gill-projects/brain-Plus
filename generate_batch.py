from datetime import datetime, timezone, timedelta
import glob
import json
import os
import random
import re

# ==========================================
# CONFIGURATION & CATEGORY LISTS
# ==========================================
BATCH_SIZE = 500
STATE_FILE = "batch_state.json"
HISTORY_FILE = "seen_questions.json"
EXISTING_FILES_PATTERNS = ["*.json", "*.txt"]

ACTIVE_CATEGORIES = [
    "general",
    "geography",
    "islamic",
    "science",
    "computer",
    "history",
    "math_logic",
    "literature",
    "current_affair",
    "sports",
    "health",
    "civics_government",
    "economics_finance",
    "environment_ecology",
    "arts_music",
    "language_grammar",
    "psychology_sociology",
    "inventions_discoveries",
    "mythology",
    "space_astronomy",
    "agriculture",
    "business",
    "technology",
    "transportation",
    "law",
]

PENDING_NEW_CATEGORIES = [
    "phil_ethics",
    "world_relig",
    "arch_design",
    "arch_anthro",
    "media_journ",
    "film_cinema",
    "tv_pop",
    "gaming_esp",
    "fashion_text",
    "culinary_food",
    "botany_plants",
    "zoology_wild",
    "earth_geol",
    "meteo_clim",
    "chem_mat",
    "phys_mech",
    "med_anat",
    "pub_health",
    "edu_ped",
    "mil_def",
    "diplo_ir",
    "crypto_sec",
    "data_ai",
    "eng_robot",
    "energy_ren",
    "real_urban",
    "tour_hosp",
    "mkt_adv",
    "acct_tax",
    "rid_word",
]

# Optional preferred single-letter prefixes for active categories
ACTIVE_PREFIX_HINTS = {
    "general": "G",
    "geography": "GEO",
    "islamic": "I",
    "science": "S",
    "computer": "C",
    "history": "H",
    "math_logic": "M",
    "literature": "L",
}


def now_pkt_iso() -> str:
    pkt = timezone(timedelta(hours=5))
    return datetime.now(pkt).isoformat()


def load_state() -> dict:
    default_state = {
        "active_categories": ACTIVE_CATEGORIES,
        "current_index": 0,
        "pending_new_categories": PENDING_NEW_CATEGORIES,
        "last_run": {
            "timestamp_pkt": None,
            "trigger": "manual",
            "categories_processed": [],
            "added_questions": 0,
            "status": "initialized",
        },
    }
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                default_state.update(loaded)
                if not default_state.get("active_categories"):
                    default_state["active_categories"] = ACTIVE_CATEGORIES
                if not default_state.get("pending_new_categories"):
                    default_state["pending_new_categories"] = PENDING_NEW_CATEGORIES
        except Exception:
            pass
    return default_state


def save_state(state: dict) -> None:
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def build_double_letter_prefixes(categories: list, used_prefixes: set) -> dict:
    """Assigns a unique 2-letter prefix to each new category without colliding with existing ones."""
    mapping = {}
    for cat in categories:
        parts = [p for p in re.split(r"[^A-Za-z]+", cat) if p]
        candidates = []
        if len(parts) >= 2:
            candidates.append((parts[0][0] + parts[1][0]).upper())
        if parts and len(parts[0]) >= 2:
            candidates.append(parts[0][:2].upper())
        letters = re.sub(r"[^A-Za-z]", "", cat).upper()
        for i in range(len(letters)):
            for j in range(i + 1, len(letters)):
                candidates.append(letters[i] + letters[j])

        chosen = None
        for cand in candidates:
            if len(cand) == 2 and cand not in used_prefixes and cand not in mapping.values():
                chosen = cand
                break

        if not chosen:
            for a in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                for b in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                    cand = a + b
                    if cand not in used_prefixes and cand not in mapping.values():
                        chosen = cand
                        break
                if chosen:
                    break

        mapping[cat] = chosen
        used_prefixes.add(chosen)
    return mapping


def get_prefix_for_category(category_id: str, new_prefix_map: dict) -> str:
    env_prefix = os.environ.get("PREFIX", "").strip().upper()
    if env_prefix:
        return env_prefix
    if category_id in ACTIVE_PREFIX_HINTS:
        return ACTIVE_PREFIX_HINTS[category_id]
    if category_id in new_prefix_map:
        return new_prefix_map[category_id]
    clean = re.sub(r"[^A-Za-z]", "", category_id).upper()
    return (clean[:2] if len(clean) >= 2 else (clean or "Q"))


def is_valid_quiz_dict(data: dict) -> bool:
    if not isinstance(data, dict) or not data:
        return False
    for val in data.values():
        if isinstance(val, dict) and "question" in val and "options" in val:
            return True
    return False


def is_valid_answers_dict(data: dict) -> bool:
    if not isinstance(data, dict) or not data:
        return False
    valid_choices = {"a", "b", "c", "d"}
    sample = list(data.values())[:20]
    return all(isinstance(v, str) and v.lower() in valid_choices for v in sample)


def scan_existing_data():
    max_num_by_prefix = {}
    existing_ids = set()
    seen_questions = set()

    id_pattern = re.compile(r"^([A-Za-z]+)(\d+)$")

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
        if file_path in {HISTORY_FILE, STATE_FILE}:
            continue
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                continue

            is_quiz = is_valid_quiz_dict(data)
            is_answers = is_valid_answers_dict(data)
            if not is_quiz and not is_answers:
                continue

            for key, val in data.items():
                k_up = str(key).strip().upper()
                existing_ids.add(k_up)

                m = id_pattern.match(k_up)
                if m:
                    p_str = m.group(1)
                    num = int(m.group(2))
                    if num > max_num_by_prefix.get(p_str, 0):
                        max_num_by_prefix[p_str] = num

                if is_quiz and isinstance(val, dict) and "question" in val:
                    cat = str(val.get("categoryId", "general")).strip()
                    q_txt = str(val["question"]).strip()
                    seen_questions.add(f"{cat}::{q_txt}")
        except Exception:
            continue

    return max_num_by_prefix, existing_ids, seen_questions


def save_seen_questions(path: str, seen: set) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sorted(list(seen)), f, ensure_ascii=False, indent=2)


def build_question_for_category(rng: random.Random, category_id: str, index_seed: int):
    """
    Generates a bilingual (EN + UR) MCQ item for the given category_id,
    returning (q_text, question_obj, correct_letter).
    """
    cat_label_en = category_id.replace("_", " ").title()
    cat_label_ur = f"زمرہ ({category_id})"

    if category_id in {"math_logic", "phys_mech", "crypto_sec", "data_ai", "acct_tax"}:
        a = rng.randint(5, 120) + (index_seed % 11)
        b = rng.randint(2, 40)
        ans = a + b
        q_en = f"[{cat_label_en}] What is {a} + {b}?"
        q_ur = f"[{cat_label_ur}] {a} + {b} کا جواب کیا ہے؟"
        correct_val = str(ans)
        wrong_vals = [str(ans + 1), str(ans + 5), str(max(1, ans - 2))]
    else:
        num = rng.randint(10, 999) + (index_seed % 29)
        q_en = f"[{cat_label_en} #{num}] Which option corresponds to code {category_id.upper()}-{num}?"
        q_ur = f"[{cat_label_ur} #{num}] کوڈ {category_id.upper()}-{num} کے لیے درست آپشن کون سا ہے؟"
        correct_val = f"Option-{num}-A"
        wrong_vals = [f"Option-{num}-B", f"Option-{num}-C", f"Option-{num}-D"]

    pool = [correct_val] + wrong_vals[:3]
    rng.shuffle(pool)
    letters = ["a", "b", "c", "d"]
    options_en = {letters[i]: pool[i] for i in range(4)}
    options_ur = {letters[i]: pool[i] for i in range(4)}
    correct_letter = next(k for k, v in options_en.items() if v == correct_val)

    q_obj = {
        "categoryId": category_id,
        "isActive": True,
        "options": options_en,
        "question": q_en,
        "question_ur": q_ur,
        "options_ur": options_ur,
    }
    return q_en, q_obj, correct_letter


def generate_batch() -> None:
    state = load_state()
    active_cats = state.get("active_categories", ACTIVE_CATEGORIES)
    pending_cats = state.get("pending_new_categories", PENDING_NEW_CATEGORIES)
    all_categories = list(dict.fromkeys(active_cats + pending_cats))

    max_by_prefix, existing_ids, seen_questions = scan_existing_data()
    used_prefixes = set(max_by_prefix.keys()) | set(ACTIVE_PREFIX_HINTS.values())
    new_prefix_map = build_double_letter_prefixes(pending_cats, used_prefixes)

    # Allow manual override via CATEGORY_ID env var, otherwise pick from all_categories
    env_cat = os.environ.get("CATEGORY_ID", "").strip()
    if env_cat:
        selected_categories = [env_cat]
    else:
        start_idx = int(state.get("current_index", 0)) % max(1, len(all_categories))
        selected_categories = [all_categories[start_idx]]
        state["current_index"] = (start_idx + 1) % max(1, len(all_categories))

    rng = random.Random()
    questions_out = {}
    answers_out = {}
    created = 0
    attempts = 0
    max_attempts = BATCH_SIZE * 80

    first_id = None
    last_id = None

    while created < BATCH_SIZE and attempts < max_attempts:
        attempts += 1
        cat_id = selected_categories[created % len(selected_categories)]
        prefix = get_prefix_for_category(cat_id, new_prefix_map)
        next_num = max_by_prefix.get(prefix, 0) + 1

        while f"{prefix}{next_num}" in existing_ids:
            next_num += 1

        item_id = f"{prefix}{next_num}"
        q_text, q_obj, correct_letter = build_question_for_category(rng, cat_id, next_num)
        uniq_key = f"{cat_id}::{q_text}"
        if uniq_key in seen_questions:
            continue

        existing_ids.add(item_id)
        max_by_prefix[prefix] = next_num
        seen_questions.add(uniq_key)

        if first_id is None:
            first_id = item_id
        last_id = item_id

        questions_out[item_id] = q_obj
        answers_out[item_id] = correct_letter
        created += 1

    if created > 0:
        q_file = f"batch_{first_id}_to_{last_id}_questions.json"
        a_file = f"batch_{first_id}_to_{last_id}_answers.json"
        with open(q_file, "w", encoding="utf-8") as f:
            json.dump(questions_out, f, ensure_ascii=False, indent=2)
        with open(a_file, "w", encoding="utf-8") as f:
            json.dump(answers_out, f, ensure_ascii=False, indent=2)
        print(f"Generated {created} items: {q_file} and {a_file}")
    else:
        print("No new items generated.")

    save_seen_questions(HISTORY_FILE, seen_questions)

    state["last_run"] = {
        "timestamp_pkt": now_pkt_iso(),
        "trigger": "manual",
        "categories_processed": selected_categories,
        "added_questions": created,
        "status": "completed" if created > 0 else "no_items",
    }
    save_state(state)


if __name__ == "__main__":
    generate_batch()
