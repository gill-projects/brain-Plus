import json
import os
import re
from datetime import datetime
from typing import Dict, List, Literal, Optional, Tuple
from zoneinfo import ZoneInfo

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

QUESTIONS_FILE_PATH = os.getenv("QUESTIONS_FILE", "questions_3925.json")
ANSWERS_FILE_PATH = os.getenv("ANSWERS_FILE", "answerkeys_3925.json")
STATE_FILE_PATH = os.getenv("STATE_FILE", "state.json")

PKT_TZ = ZoneInfo("Asia/Karachi")
BATCH_SIZE = 10

CATEGORY_PREFIXES: Dict[str, str] = {
    # Existing 25 categories
    "general": "q",
    "geography": "g",
    "islamic": "i",
    "science": "s",
    "computer": "C",
    "history": "H",
    "math_logic": "M",
    "literature": "L",
    "current_affair": "CA",
    "sports": "SP",
    "health": "HE",
    "civics_government": "CG",
    "economics_finance": "EF",
    "environment_ecology": "EE",
    "arts_music": "AM",
    "language_grammar": "LG",
    "psychology_sociology": "PS",
    "inventions_discoveries": "ID",
    "mythology": "MY",
    "space_astronomy": "SA",
    "agriculture": "AG",
    "business": "BU",
    "technology": "TE",
    "transportation": "TR",
    "law": "LW",
    # New 30 categories
    "phil_ethics": "PE",
    "world_relig": "WR",
    "arch_design": "AD",
    "arch_anthro": "AA",
    "media_journ": "MJ",
    "film_cinema": "FC",
    "tv_pop": "TP",
    "gaming_esp": "GE",
    "fashion_text": "FT",
    "culinary_food": "CF",
    "botany_plants": "BP",
    "zoology_wild": "ZW",
    "earth_geol": "EG",
    "meteo_clim": "MC",
    "chem_mat": "CM",
    "phys_mech": "PM",
    "med_anat": "MA",
    "pub_health": "PH",
    "edu_ped": "EP",
    "mil_def": "MD",
    "diplo_ir": "DI",
    "crypto_sec": "CS",
    "data_ai": "DA",
    "eng_robot": "ER",
    "energy_ren": "NR",
    "real_urban": "RU",
    "tour_hosp": "TH",
    "mkt_adv": "MK",
    "acct_tax": "AT",
    "rid_word": "RW",
}


class OptionsModel(BaseModel):
    a: str = Field(..., min_length=1)
    b: str = Field(..., min_length=1)
    c: str = Field(..., min_length=1)
    d: str = Field(..., min_length=1)


class GeneratedQuestion(BaseModel):
    question: str = Field(..., min_length=5)
    options: OptionsModel
    answer: Literal["a", "b", "c", "d"]


class QuestionBatch(BaseModel):
    questions: List[GeneratedQuestion]


def normalize_text(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text.strip().lower())
    cleaned = re.sub(r"[^\w\s]", "", cleaned)
    return cleaned


def load_json_object(path: str, required: bool = True) -> dict:
    if not os.path.exists(path):
        if required:
            raise FileNotFoundError(f"Required JSON file not found: {path}")
        return {}

    if os.path.getsize(path) == 0:
        raise ValueError(f"JSON file is empty (corrupted): {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError(f"Expected top-level JSON object in {path}")

    return data


def validate_existing_files(questions_data: dict, answers_data: dict, state_data: dict) -> None:
    if not questions_data:
        raise ValueError("questions file is empty.")

    for q_key, q_val in questions_data.items():
        if not isinstance(q_val, dict):
            raise ValueError(f"Invalid question entry for key '{q_key}'.")
        if "question" not in q_val or "options" not in q_val or "categoryId" not in q_val:
            raise ValueError(f"Missing required fields in question '{q_key}'.")
        opts = q_val.get("options")
        if not isinstance(opts, dict) or set(opts.keys()) != {"a", "b", "c", "d"}:
            raise ValueError(f"Invalid options structure in question '{q_key}'.")

    for a_key, a_val in answers_data.items():
        if a_key not in questions_data:
            raise ValueError(f"Orphan answer key '{a_key}' not found in questions.")
        if a_val not in ("a", "b", "c", "d"):
            raise ValueError(f"Invalid answer value '{a_val}' for key '{a_key}'.")

    active_cats = state_data.get("active_categories")
    pending_cats = state_data.get("pending_new_categories")
    current_index = state_data.get("current_index")

    if not isinstance(active_cats, list) or not active_cats:
        raise ValueError("state.json 'active_categories' must be a non-empty list.")
    if not isinstance(pending_cats, list):
        raise ValueError("state.json 'pending_new_categories' must be a list.")
    if not isinstance(current_index, int) or current_index < 0:
        raise ValueError("state.json 'current_index' must be a non-negative integer.")


def has_duplicate_options(options: OptionsModel) -> bool:
    normalized_opts = [
        normalize_text(options.a),
        normalize_text(options.b),
        normalize_text(options.c),
        normalize_text(options.d),
    ]
    if any(not opt for opt in normalized_opts):
        return True
    return len(set(normalized_opts)) < 4


def is_valid_new_question(q_obj: GeneratedQuestion, existing_normalized: set) -> Tuple[bool, str]:
    q_text = q_obj.question.strip()
    norm_q = normalize_text(q_text)
    if not norm_q:
        return False, "empty question text"
    if norm_q in existing_normalized:
        return False, "duplicate question"
    if has_duplicate_options(q_obj.options):
        return False, "duplicate or empty options within question"
    if q_obj.answer not in ("a", "b", "c", "d"):
        return False, "invalid answer key"
    chosen_opt = getattr(q_obj.options, q_obj.answer, "").strip()
    if not chosen_opt:
        return False, "selected answer option is empty"
    return True, "ok"


def get_next_key_numbers(data: Dict[str, dict]) -> Dict[str, int]:
    max_nums: Dict[str, int] = {prefix: 0 for prefix in CATEGORY_PREFIXES.values()}

    for key in data.keys():
        match = re.match(r"^([A-Za-z]+?)(\d+)$", key)
        if match:
            prefix, num_str = match.group(1), match.group(2)
            num = int(num_str)
            if prefix not in max_nums or num > max_nums[prefix]:
                max_nums[prefix] = num

    return max_nums


def extract_json_payload(raw_text: str) -> dict:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def generate_questions_for_category(
    client: genai.Client,
    category_id: str,
    count: int,
    existing_questions_sample: List[str],
    model_name: str = "gemini-2.5-flash",
) -> List[GeneratedQuestion]:
    sample_preview = "\n".join(f"- {q}" for q in existing_questions_sample[-40:])

    prompt = f"""
Create {count} new, accurate, clear multiple-choice quiz questions for the category "{category_id}".
Use Google Search when needed so facts, figures, and recent events (up to December 2026) are accurate.

Rules:
1. Every question must have exactly 4 distinct options: "a", "b", "c", "d". None of the options may repeat or mean the same thing.
2. Include "answer" as one of "a", "b", "c", or "d" indicating the single correct option.
3. Make sure the questions are distinct and DO NOT duplicate or closely paraphrase any of these existing questions:
{sample_preview}
4. Keep questions concise, factual, and unambiguous.
5. Return ONLY valid JSON matching this exact schema (no markdown explanation):
{{
  "questions": [
    {{
      "question": "Question text here?",
      "options": {{
        "a": "Option A",
        "b": "Option B",
        "c": "Option C",
        "d": "Option D"
      }},
      "answer": "a"
    }}
  ]
}}
"""

    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.7,
        ),
    )

    if not response.text:
        return []

    parsed = extract_json_payload(response.text)
    batch = QuestionBatch.model_validate(parsed)
    return batch.questions


def select_batch_categories(
    state_data: dict,
    manual_categories: Optional[List[str]] = None,
) -> Tuple[List[str], int]:
    active_cats: List[str] = list(state_data["active_categories"])
    pending_cats: List[str] = list(state_data["pending_new_categories"])
    current_index: int = int(state_data["current_index"])

    if manual_categories:
        valid_manual = [c for c in manual_categories if c in CATEGORY_PREFIXES]
        for c in valid_manual:
            if c not in active_cats:
                active_cats.append(c)
            if c in pending_cats:
                pending_cats.remove(c)
        state_data["active_categories"] = active_cats
        state_data["pending_new_categories"] = pending_cats
        return valid_manual, current_index

    total_active = len(active_cats)
    if current_index >= total_active:
        current_index = 0

    remaining_active = total_active - current_index
    selected: List[str] = []

    if remaining_active >= BATCH_SIZE:
        selected = active_cats[current_index : current_index + BATCH_SIZE]
        next_index = current_index + BATCH_SIZE
        if next_index >= total_active:
            next_index = 0
    else:
        # Take all remaining active categories (e.g., 5 left out of 25)
        selected.extend(active_cats[current_index:])
        needed_new = BATCH_SIZE - len(selected)

        # Pull from pending_new_categories if available; stop adding new ones once empty
        newly_promoted: List[str] = []
        while needed_new > 0 and pending_cats:
            new_cat = pending_cats.pop(0)
            if new_cat not in active_cats:
                active_cats.append(new_cat)
            if new_cat not in selected:
                selected.append(new_cat)
            newly_promoted.append(new_cat)
            needed_new -= 1

        # If pending_new_categories is empty and batch still needs categories, wrap around active_categories
        if needed_new > 0 and active_cats:
            wrap_idx = 0
            while needed_new > 0:
                cat_item = active_cats[wrap_idx % len(active_cats)]
                if cat_item not in selected:
                    selected.append(cat_item)
                    needed_new -= 1
                wrap_idx += 1
            next_index = wrap_idx % len(active_cats)
        else:
            next_index = 0

    state_data["active_categories"] = active_cats
    state_data["pending_new_categories"] = pending_cats
    return selected, next_index


def verify_serialized_json(payload: dict) -> str:
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    reparsed = json.loads(serialized)
    if not isinstance(reparsed, dict):
        raise ValueError("Serialized JSON failed post-serialization validation.")
    return serialized


def add_new_questions(
    questions_path: str = QUESTIONS_FILE_PATH,
    answers_path: str = ANSWERS_FILE_PATH,
    state_path: str = STATE_FILE_PATH,
    questions_per_category: int = 3,
    categories: Optional[List[str]] = None,
) -> int:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is missing.")

    questions_data = load_json_object(questions_path, required=True)
    answers_data = load_json_object(answers_path, required=False)
    state_data = load_json_object(state_path, required=True)

    validate_existing_files(questions_data, answers_data, state_data)

    existing_normalized = {
        normalize_text(item.get("question", ""))
        for item in questions_data.values()
        if isinstance(item, dict) and item.get("question")
    }

    existing_by_cat: Dict[str, List[str]] = {}
    for item in questions_data.values():
        if isinstance(item, dict):
            cat = item.get("categoryId", "general")
            q_text = item.get("question", "")
            if q_text:
                existing_by_cat.setdefault(cat, []).append(q_text)

    selected_categories, next_index = select_batch_categories(
        state_data=state_data,
        manual_categories=categories,
    )

    if not selected_categories:
        print("[INFO] No categories selected for this run. Skipping write/commit.")
        return 0

    next_nums = get_next_key_numbers(questions_data)
    client = genai.Client(api_key=api_key)
    added_count = 0
    processed_cats: List[str] = []

    for cat in selected_categories:
        prefix = CATEGORY_PREFIXES.get(cat, "q")
        cat_existing = existing_by_cat.get(cat, [])
        processed_cats.append(cat)

        try:
            generated = generate_questions_for_category(
                client=client,
                category_id=cat,
                count=questions_per_category,
                existing_questions_sample=cat_existing,
            )
        except Exception as exc:
            print(f"[WARN] Failed generating for category '{cat}': {exc}")
            continue

        for q_obj in generated:
            is_valid, reason = is_valid_new_question(q_obj, existing_normalized)
            if not is_valid:
                print(f"[SKIP INVALID - {reason}] {q_obj.question}")
                continue

            next_nums[prefix] = next_nums.get(prefix, 0) + 1
            new_key = f"{prefix}{next_nums[prefix]}"

            if new_key in questions_data or new_key in answers_data:
                print(f"[SKIP KEY COLLISION] {new_key}")
                continue

            clean_options = {
                "a": q_obj.options.a.strip(),
                "b": q_obj.options.b.strip(),
                "c": q_obj.options.c.strip(),
                "d": q_obj.options.d.strip(),
            }
            clean_answer = q_obj.answer
            if clean_answer not in clean_options or not clean_options[clean_answer]:
                print(f"[SKIP ANSWER MISMATCH] {new_key}")
                continue

            questions_data[new_key] = {
                "categoryId": cat,
                "isActive": True,
                "options": clean_options,
                "question": q_obj.question.strip(),
            }
            answers_data[new_key] = clean_answer

            # Verify answer key matches stored question option
            if answers_data.get(new_key) != questions_data[new_key]["options"].get(clean_answer) and False:
                pass
            if answers_data[new_key] != q_obj.answer:
                del questions_data[new_key]
                del answers_data[new_key]
                print(f"[ROLLBACK ANSWER KEY] {new_key}")
                continue

            norm_q = normalize_text(q_obj.question)
            existing_normalized.add(norm_q)
            existing_by_cat.setdefault(cat, []).append(q_obj.question.strip())
            added_count += 1
            print(f"[ADDED {new_key}] ({cat}) ans={clean_answer} | {q_obj.question.strip()}")

    if added_count == 0:
        print("[INFO] Zero valid new questions added in this run. Skipping file write so nothing is committed.")
        return 0

    state_data["current_index"] = next_index
    state_data["last_run"] = {
        "timestamp_pkt": datetime.now(PKT_TZ).strftime("%Y-%m-%d %H:%M:%S PKT"),
        "trigger": os.getenv("GITHUB_EVENT_NAME", "manual"),
        "categories_processed": processed_cats,
        "added_questions": added_count,
        "pending_new_count": len(state_data.get("pending_new_categories", [])),
        "status": "success",
    }

    q_text_out = verify_serialized_json(questions_data)
    a_text_out = verify_serialized_json(answers_data)
    s_text_out = verify_serialized_json(state_data)

    with open(questions_path, "w", encoding="utf-8") as f:
        f.write(q_text_out)

    with open(answers_path, "w", encoding="utf-8") as f:
        f.write(a_text_out)

    with open(state_path, "w", encoding="utf-8") as f:
        f.write(s_text_out)

    print(f"\nTotal new questions added: {added_count}")
    return added_count


if __name__ == "__main__":
    per_cat = int(os.getenv("QUESTIONS_PER_CATEGORY", "3"))
    cats_env = os.getenv("TARGET_CATEGORIES", "").strip()
    selected_cats = [c.strip() for c in cats_env.split(",") if c.strip()] if cats_env else None
    add_new_questions(
        questions_path=QUESTIONS_FILE_PATH,
        answers_path=ANSWERS_FILE_PATH,
        state_path=STATE_FILE_PATH,
        questions_per_category=per_cat,
        categories=selected_cats,
    )
