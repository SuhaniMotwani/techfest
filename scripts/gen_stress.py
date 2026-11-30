"""Tooling: synthetic stress-test generator from catalogue.csv (never imported by src/)."""
import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
STARTER_KIT = ROOT / "starter_kit"
SRC_DIR = ROOT / "src"
for p in (str(STARTER_KIT), str(SRC_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import search as sk_search  # noqa: E402
from agent.vocab import Vocab  # noqa: E402

STRESS_DIR = ROOT / "outputs" / "stress"

OPENINGS_EN = [
    "hey, can you show me",
    "I need",
    "looking to buy",
    "got any",
    "any chance you have",
    "could you find me",
    "show options for",
    "searching for",
]
OPENINGS_HI = [
    "mujhe",
    "mere liye",
    "bhai sahab, dikhao",
    "kya aapke paas",
    "aapke paas",
]

CAT_SYNONYMS_EN: Dict[str, List[str]] = {
    "running shoes": ["running shoes", "runners", "jogging shoes", "running sneakers", "marathon shoes"],
    "sneakers": ["sneakers", "casual shoes", "trainers", "kicks", "canvas shoes"],
    "sandals": ["sandals", "floaters", "slides", "flip flops", "chappals"],
    "hoodies": ["hoodies", "hoodie", "hooded sweatshirt", "hooded pullover", "hoody"],
    "jackets": ["jackets", "jacket", "windcheater", "windbreaker", "coat"],
    "shirts": ["shirts", "shirt", "formal shirt", "casual shirt", "collared shirt"],
    "t-shirts": ["t-shirts", "t-shirt", "tshirt", "t shirt", "tee", "tee shirt"],
    "track pants": ["track pants", "joggers", "sweatpants", "lowers", "trackies"],
    "jeans": ["jeans", "denim pants", "denim trousers"],
    "kurtas": ["kurtas", "kurta", "kurti"],
    "dresses": ["dresses", "dress", "gown", "frock"],
    "backpacks": ["backpacks", "backpack", "rucksack", "daypack", "bag pack"],
    "caps": ["caps", "cap", "baseball cap", "sun cap"],
    "wallets": ["wallets", "wallet", "billfold", "card holder"],
    "watches": ["watches", "watch", "wristwatch", "timepiece"],
    "headphones": ["headphones", "headset", "earphones", "over-ear"],
}

CAT_SYNONYMS_HI: Dict[str, List[str]] = {
    "caps": ["cap", "topi", "topee"],
    "watches": ["watch", "ghadi", "ghadiyan"],
    "kurtas": ["kurta", "kurti"],
    "backpacks": ["backpack", "rucksack"],
    "running shoes": ["running shoes", "jogging shoes"],
    "sneakers": ["sneakers", "casual sneakers"],
    "sandals": ["sandals", "chappal", "slides"],
}

COLOUR_VARIANTS_HI: Dict[str, List[str]] = {
    "black": ["kaala", "kala", "kaalaa", "kaale", "kali"],
    "white": ["safed", "safaid"],
    "red": ["laal", "lal"],
    "blue": ["neela", "nila", "neele"],
    "green": ["hara", "haraa", "hare"],
    "yellow": ["peela", "pila", "peele"],
    "pink": ["gulabi", "gulaabi"],
    "brown": ["bhura", "bhoora"],
    "gold": ["sunehri"],
    "silver": ["chandi", "chaandi"],
}

NUM_WORDS_SMALL = {
    "6": "six", "7": "seven", "8": "eight", "9": "nine", "10": "ten", "11": "eleven",
    "28": "twenty eight", "30": "thirty", "32": "thirty two", "34": "thirty four", "36": "thirty six",
}
HI_NUM_SMALL = {
    "6": "chhe", "7": "saat", "8": "aath", "9": "nau", "10": "das", "11": "gyarah",
}
EN_NUM_WORDS_PRICE = {
    500: "five hundred",
    800: "eight hundred",
    1000: "one thousand",
    1500: "fifteen hundred",
    2000: "two thousand",
    2500: "twenty five hundred",
    3000: "three thousand",
    3500: "thirty five hundred",
    4000: "four thousand",
    4500: "forty five hundred",
    5000: "five thousand",
    6000: "six thousand",
    7500: "seven thousand five hundred",
}
HI_PRICE_PHRASES = {
    1500: ["pandrah sau", "dedh hazaar"],
    2000: ["do hazaar", "bees sau"],
    2500: ["dhai hazaar", "pachchees sau"],
    3000: ["teen hazaar"],
    3500: ["saadhe teen hazaar", "teen hazaar paanch sau"],
    5000: ["paanch hazaar"],
}
SPOKEN_APPAREL = {
    "XS": ["XS", "extra small"],
    "S": ["S", "small"],
    "M": ["M", "medium"],
    "L": ["L", "large"],
    "XL": ["XL", "extra large", "XL size"],
    "XXL": ["XXL", "double XL", "2XL"],
}

OCCASION_NOISE = [
    "for my brother's wedding",
    "for the gym",
    "for college travel",
    "for office wear",
    "as a birthday gift",
    "for weekend hiking",
]
UNKNOWN_DISTRACTORS = [
    "instead of loafers",
    "not boots",
    "skipping shorts",
    "unlike a sweater",
]
CORRECTION_MARKERS_EN = [
    "oops,", "sorry,", "wait,", "I mean", "actually,", "no, change that to", "make that", "rather",
]
CORRECTION_MARKERS_HI = [
    "nahi,", "matlab", "ruko,", "ya phir",
]


def format_price_en(val: int, rng: random.Random) -> str:
    choices = [
        str(val),
        f"{val:,}",
        f"₹{val}",
        f"Rs {val}",
        f"Rs. {val:,}/-",
    ]
    if val % 1000 == 0:
        k = val // 1000
        choices.extend([f"{k}k", f"{k}K"])
    elif val % 100 == 0:
        choices.append(f"{val / 1000:.1f}k")
    if val in EN_NUM_WORDS_PRICE:
        choices.append(EN_NUM_WORDS_PRICE[val])
    if val >= 1000 and val % 1000 == 500:
        choices.append(f"{val // 1000} thousand 5 hundred")
    return rng.choice(choices)


def format_budget_en(val: int, rng: random.Random) -> str:
    amt = format_price_en(val, rng)
    patterns = [
        f"under {amt}",
        f"below {amt}",
        f"not more than {amt}",
        f"within {amt}",
        f"up to {amt}",
        f"max {amt}",
        f"budget of {amt}",
        f"{amt} or less",
    ]
    return rng.choice(patterns)


def format_budget_hi(val: int, rng: random.Random) -> str:
    if val in HI_PRICE_PHRASES and rng.random() < 0.6:
        amt = rng.choice(HI_PRICE_PHRASES[val])
    else:
        amt = rng.choice([str(val), f"{val:,}"])
    suf = rng.choice(["tak", "se kam", "ke andar", "ke neeche", "se zyada nahi"])
    return f"{amt} {suf}"


def format_size(sz: str, rng: random.Random, is_hi: bool) -> str:
    if sz in SPOKEN_APPAREL:
        form = rng.choice(SPOKEN_APPAREL[sz])
        if form in ("S", "M", "L"):
            return rng.choice([f"size {form}", f"{form} size"])
        if rng.random() < 0.5:
            return rng.choice([f"size {form}", f"{form} size"])
        return form
    if sz in ("28", "30", "32", "34", "36"):
        forms = [f"waist {sz}", f"size {sz}", f"{sz} waist"]
        if sz in NUM_WORDS_SMALL:
            forms.append(f"waist {NUM_WORDS_SMALL[sz]}")
        return rng.choice(forms)
    # Footwear 6..11
    forms = [f"size {sz}", f"UK {sz}", f"{sz} UK", f"{sz} number"]
    if sz in NUM_WORDS_SMALL:
        forms.append(f"size {NUM_WORDS_SMALL[sz]}")
    if is_hi and sz in HI_NUM_SMALL:
        forms.append(f"{HI_NUM_SMALL[sz]} number")
        forms.append(f"naap {HI_NUM_SMALL[sz]}")
    return rng.choice(forms)


def format_colour(col: str, rng: random.Random, is_hi: bool) -> str:
    if is_hi and col in COLOUR_VARIANTS_HI and rng.random() < 0.7:
        return rng.choice(COLOUR_VARIANTS_HI[col])
    if col in ("blue", "green", "grey", "maroon", "red", "pink") and rng.random() < 0.25:
        mod = rng.choice(["dark", "light", "deep"])
        return f"{mod} {col}"
    if col == "grey" and rng.random() < 0.25:
        return "gray"
    return col


def extract_title_fragment(row: Dict[str, Any], vocab: Vocab, rng: random.Random) -> Optional[str]:
    """Pull only safe non-category product-line tokens (e.g. 'Flux 4', '24L', 'Anti-Theft')."""
    head = str(row["title"]).split(",")[0].strip()
    parts = head.split()
    if len(parts) < 3:
        return None
    start_idx = 2 if parts[:2] == ["Kesar", "Loom"] else 1
    cat_words = str(row["category"]).lower().split()
    if (
        len(parts) - start_idx > len(cat_words)
        and [p.lower() for p in parts[-len(cat_words):]] == cat_words
    ):
        end_idx = len(parts) - len(cat_words)
    else:
        end_idx = len(parts) - 1
    mid = parts[start_idx:end_idx]
    clean_mid = [tok for tok in mid if not vocab.scan([tok])]
    if not clean_mid:
        return None
    if len(clean_mid) >= 2 and rng.random() < 0.6:
        cand = " ".join(clean_mid[:2])
        if not vocab.scan(cand.split()):
            return cand
    return rng.choice(clean_mid)


def full_product_line_category(row: Dict[str, Any], vocab: Vocab) -> Optional[str]:
    """Return full non-brand product-line phrase only when it maps cleanly to the SAME category."""
    head = str(row["title"]).split(",")[0].strip()
    parts = head.split()
    start_idx = 2 if parts[:2] == ["Kesar", "Loom"] else 1
    tail = parts[start_idx:]
    if len(tail) < 2:
        return None
    phrase = " ".join(tail).lower()
    mentions = vocab.scan(tail)
    if (
        len(mentions) == 1
        and mentions[0].field == "category"
        and mentions[0].value_or_candidates == row["category"]
        and mentions[0].confidence == "high"
    ):
        return phrase
    return None


def build_synthetic_request(
    idx: int,
    cat: List[Dict[str, Any]],
    all_values: Dict[str, List[str]],
    vocab: Vocab,
    rng: random.Random,
) -> Optional[Dict[str, Any]]:
    row = rng.choice(cat)
    gold: Dict[str, Any] = {
        "category": row["category"],
        "colour": row["colour"],
        "size": row["size"] if row["size"] else None,
        "brand": row["brand"] if rng.random() < 0.85 else None,
        "max_price": None,
    }

    # Decide max_price cleanly from a discrete rupee ceiling >= row["price"]
    if rng.random() < 0.78:
        candidates = [p for p in (500, 800, 1000, 1500, 2000, 2500, 3000, 3500, 4000, 4500, 5000, 6000, 7500, 9000) if p >= row["price"]]
        if candidates:
            # Prefer tightest 1-2 ceilings so gold filters pin 1 row
            gold["max_price"] = rng.choice(candidates[:2])

    # Verify gold filters pin down EXACTLY row["product_id"]
    hits = sk_search.search("", gold, k=2)
    if len(hits) != 1 or hits[0]["product_id"] != row["product_id"]:
        return None

    is_hi = rng.random() < 0.15
    has_corr = rng.random() < 0.22
    has_late = (not has_corr) and rng.random() < 0.18

    tags: List[str] = []
    if has_corr:
        tags.append("correction")
    if has_late:
        tags.append("late_constraint")
    if is_hi:
        tags.append("code_mixed")

    # Build positive field phrases
    present_fields = [k for k in ("category", "colour", "size", "brand", "max_price") if gold[k] is not None]
    rng.shuffle(present_fields)

    late_field: Optional[str] = None
    if has_late and len(present_fields) >= 2:
        late_field = present_fields.pop()

    corr_field: Optional[str] = None
    corr_wrong_phrase: Optional[str] = None
    corr_at_end = False
    if has_corr and present_fields:
        corr_field = rng.choice(present_fields)
        corr_at_end = rng.random() < 0.35

    def render_field(field: str, val: Any) -> str:
        if field == "category":
            if not is_hi and rng.random() < 0.15:
                full_line = full_product_line_category(row, vocab)
                if full_line is not None:
                    return full_line
            pool = CAT_SYNONYMS_HI.get(val, CAT_SYNONYMS_EN[val]) if is_hi else CAT_SYNONYMS_EN[val]
            return rng.choice(pool)
        if field == "colour":
            return format_colour(val, rng, is_hi)
        if field == "size":
            return format_size(val, rng, is_hi)
        if field == "brand":
            return rng.choice([val, f"by {val}", f"from {val}", f"{val} brand"])
        if field == "max_price":
            return format_budget_hi(val, rng) if is_hi else format_budget_en(val, rng)
        return str(val)

    # Pick wrong value for correction
    if corr_field == "colour":
        wrong_c = rng.choice([c for c in all_values["colour"] if c != gold["colour"]])
        corr_wrong_phrase = format_colour(wrong_c, rng, is_hi)
    elif corr_field == "brand":
        wrong_b = rng.choice([b for b in all_values["brand"] if b != gold["brand"]])
        corr_wrong_phrase = wrong_b
    elif corr_field == "size":
        same_cat_sizes = sorted({r["size"] for r in cat if r["category"] == gold["category"] and r["size"] and r["size"] != gold["size"]})
        if same_cat_sizes:
            corr_wrong_phrase = format_size(rng.choice(same_cat_sizes), rng, is_hi)
        else:
            corr_field = None
    elif corr_field == "max_price":
        wrong_p = rng.choice([p for p in (1000, 1500, 2000, 3000, 4000, 5000) if p != gold["max_price"]])
        corr_wrong_phrase = format_budget_hi(wrong_p, rng) if is_hi else format_budget_en(wrong_p, rng)
    elif corr_field == "category":
        corr_field = None  # keep category valid for size consistency

    if corr_field is None and "correction" in tags:
        tags.remove("correction")
        has_corr = False

    chunks: List[str] = []
    opening = rng.choice(OPENINGS_HI if is_hi else OPENINGS_EN)
    chunks.append(opening)

    # Optional negation distractor on a field NOT equal to gold (or unknown item distractor)
    if rng.random() < 0.12:
        wrong_col = rng.choice([c for c in all_values["colour"] if c != gold["colour"]])
        chunks.append(rng.choice([f"anything but {wrong_col},", f"not {wrong_col},"]))
    elif rng.random() < 0.10:
        chunks.append(rng.choice(UNKNOWN_DISTRACTORS) + ",")

    # Optional product-line title fragment (never contains category/alias words)
    if rng.random() < 0.25:
        frag = extract_title_fragment(row, vocab, rng)
        if frag:
            chunks.append(frag)

    # Render main fields (and mid-request correction if not at end)
    puncts = ["", ",", ";", "."]
    for f in present_fields:
        if f == corr_field and corr_at_end:
            # Emit wrong value here; corrected value goes at end!
            chunks.append(corr_wrong_phrase + rng.choice(["", ","]))
            continue
        phrase = render_field(f, gold[f])
        if f == corr_field and corr_wrong_phrase is not None:
            marker = rng.choice(CORRECTION_MARKERS_HI if is_hi else CORRECTION_MARKERS_EN)
            chunks.append(f"{corr_wrong_phrase}, {marker} {phrase}" + rng.choice(["", ","]))
        else:
            chunks.append(phrase + rng.choice(puncts[:2]))

    # Optional approximate budget distractor ONLY when gold["max_price"] is None
    if gold["max_price"] is None and rng.random() < 0.15:
        approx_p = max(500, (row["price"] // 500) * 500)
        chunks.append(f"something like {approx_p}")

    # Optional occasion noise
    if rng.random() < 0.25:
        chunks.append(rng.choice(OCCASION_NOISE))

    # Trailing late constraint
    if late_field is not None:
        conj = rng.choice(["aur", "aur haan,"] if is_hi else ["and also", "oh and"])
        chunks.append(f"{conj} {render_field(late_field, gold[late_field])}")

    # Trailing correction at very end
    if corr_field is not None and corr_at_end:
        marker = rng.choice(CORRECTION_MARKERS_HI if is_hi else CORRECTION_MARKERS_EN)
        chunks.append(f"{marker} {render_field(corr_field, gold[corr_field])}")
    elif rng.random() < 0.45:
        tail_filler = rng.choice(["chahiye", "milega?", "dikhao na"] if is_hi else ["please", "thanks!", "if available?"])
        chunks.append(tail_filler)

    text = " ".join(" ".join(chunks).split())
    words = text.split()
    return {
        "id": f"syn-{idx:04d}",
        "text": text,
        "words": words,
        "filters": gold,
        "target": row["product_id"],
        "tags": tags,
    }


def generate_seed(
    seed: int,
    count: int,
    cat: List[Dict[str, Any]],
    all_values: Dict[str, List[str]],
    vocab: Vocab,
) -> Path:
    rng = random.Random(seed)
    records: List[Dict[str, Any]] = []
    while len(records) < count:
        rec = build_synthetic_request(len(records) + 1, cat, all_values, vocab, rng)
        if rec is not None:
            records.append(rec)
    STRESS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = STRESS_DIR / f"stress_{seed}.jsonl"
    with open(out_path, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return out_path


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate synthetic stress test JSONL files.")
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    ap.add_argument("--count", type=int, default=500)
    args = ap.parse_args()

    vocab = Vocab()
    cat = sk_search.load_catalogue()
    all_values = {
        "category": sorted({r["category"] for r in cat if r["category"]}),
        "colour": sorted({r["colour"] for r in cat if r["colour"]}),
        "brand": sorted({r["brand"] for r in cat if r["brand"]}),
    }
    for s in args.seeds:
        p = generate_seed(s, args.count, cat, all_values, vocab)
        print(f"wrote {args.count} stress requests to {p}")


if __name__ == "__main__":
    main()
