"""Matcher configuration: every number and switch of the pipeline, with documentation and valid ranges."""
from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field, fields
from types import MappingProxyType

ORDERS = ("auto", "family-first", "given-first")
ENTITY_TYPES = ("auto", "person", "organisation")

#: Operating points that maximise F1 on a labelled development split, per script.
DEFAULT_SCRIPT_THRESHOLDS = MappingProxyType({
    "Devanagari": 0.81, "Bengali": 0.84, "Tamil": 0.66, "Telugu": 0.73, "Kannada": 0.81, "Malayalam": 0.73,
    "Gujarati": 0.73, "Gurmukhi": 0.74, "Hangul": 0.69, "Han": 0.77,
    "Katakana": 0.79,
})


def _num(default, lo, hi, doc, group):
    return field(default=default, metadata={"lo": lo, "hi": hi, "doc": doc, "group": group})


def _flag(default, doc):
    return field(default=default, metadata={"doc": doc, "group": "Switches"})


def _choice(default, choices, doc):
    return field(default=default, metadata={"choices": choices, "doc": doc, "group": "Modes"})


_AGG, _TOK, _FOLD, _MODEL = "Aggregation", "Token scoring", "Script-specific scores", "Learned transliteration"


@dataclass(frozen=True)
class Config:
    """Immutable settings. Use :meth:`replace` (or ``NameMatcher.configure``) to derive a changed copy."""

    # --- stage 4: aggregation
    surname_weight: float = _num(0.6, 0, 1, "Surname weight (given-name weight = 1 - this)", _AGG)
    threshold: float = _num(0.85, 0, 1, "Match threshold", _AGG)
    grey_low: float = _num(0.65, 0, 1, "Grey zone lower bound (scores from here to the threshold are 'review')", _AGG)
    grey_high: float = _num(0.85, 0, 1, "Grey zone upper bound used for adjudication", _AGG)
    swap_penalty: float = _num(0.96, 0, 1, "Name-order swap multiplier", _AGG)
    missing_token_penalty: float = _num(0.05, 0, 1, "Penalty per unmatched token", _AGG)
    missing_credit: float = _num(0.30, 0, 1, "Credit when a component is missing on one side", _AGG)
    surname_veto: float = _num(0.55, 0, 1, "Surname veto below this similarity", _AGG)
    veto_cap: float = _num(0.64, 0, 1, "Score cap when vetoed", _AGG)
    native_cap: float = _num(0.80, 0, 1, "Cap for same-script homophones (different Han characters, same reading)", _AGG)
    join_penalty: float = _num(0.98, 0, 1, "Multiplier for joined-token matches (Wei Ming = Weiming)", _AGG)
    struct_penalty: float = _num(0.88, 0, 1, "Multiplier when the surname/given boundary differs", _AGG)
    initial_only_cap: float = _num(0.80, 0, 1, "Cap when only initials agree", _AGG)
    conflict_factor: float = _num(0.88, 0, 1, "Multiplier when each name (3+ words) has a word the other lacks", _AGG)
    filiation_cap: float = _num(0.70, 0, 1, "Cap for X bin Y against Y bin X", _AGG)
    organisation_translated: float = _num(0.50, 0, 1, "Operating point of organisation names in two languages", _AGG)
    organisation_concept: float = _num(0.92, 0, 1, "Organisation words with the same meaning (завод = plant)", _AGG)
    organisation_acronym: float = _num(0.90, 0, 1, "Organisation acronym vs the words it stands for", _AGG)
    organisation_form_penalty: float = _num(0.95, 0, 1, "Multiplier for different kinds of legal form (LLC / JSC)", _AGG)
    organisation_generic_only: float = _num(0.80, 0, 1, "Multiplier when only general organisation words agree", _AGG)
    patronymic_cap: float = _num(0.78, 0, 1, "Cap when patronymics conflict", _AGG)
    number_cap: float = _num(0.60, 0, 1, "Cap when regnal or generational numbers differ (Louis XV / XVI)", _AGG)
    other_surname_cap: float = _num(0.50, 0, 1, "Cap for names in characters whose surnames have nothing in common", _AGG)
    other_root_cap: float = _num(0.84, 0, 1, "Cap for Cyrillic names that agree in the ending only (Karasevich, Kutsevich)", _AGG)
    surname_only_cap: float = _num(0.60, 0, 1, "Cap when only the surname links a Chinese and a Latin name", _AGG)
    epithet_credit: float = _num(0.92, 0, 1, "Multiplier when a title or epithet was set aside on one side", _AGG)
    epithet_same_number: float = _num(0.98, 0, 1, "The same when both names carry the same number", _AGG)
    partial_credit: float = _num(0.92, 0, 1, "Multiplier for a single-token name matching part of a longer one", _AGG)

    # --- stage 3: token scoring
    sharpness: float = _num(6, 1, 20, "Jaro-Winkler power (calibration of short tokens)", _TOK)
    syllable_cap: float = _num(0.55, 0, 1, "Cap for two distinct Pinyin syllables", _TOK)
    initial_score: float = _num(0.88, 0, 1, "Initial vs full token", _TOK)
    surname_initial_score: float = _num(0.70, 0, 1, "Surname initial vs full token", _TOK)
    nickname_score: float = _num(0.92, 0, 1, "Nickname link", _TOK)
    phonetic_score: float = _num(0.86, 0, 1, "Double Metaphone agreement", _TOK)
    fold_score: float = _num(0.90, 0, 1, "Dialect-fold equality", _TOK)
    skeleton_score: float = _num(0.88, 0, 1, "Consonant-skeleton equality (Arabic, Hebrew)", _TOK)
    alt_weight: float = _num(0.97, 0, 1, "Alternative-reading weight", _TOK)
    pack_score: float = _num(0.95, 0, 1, "Name reference pack: spellings of the same name", _TOK)

    # --- script-specific channels
    slavic_fold_score: float = _num(0.90, 0, 1, "Cross-system Slavic fold (Cyrillic involved)", _FOLD)
    slavic_name_score: float = _num(0.95, 0, 1, "Equivalent Slavic given names", _FOLD)
    latin_slavic_score: float = _num(0.88, 0, 1, "Latin-to-Latin Slavic spelling fold", _FOLD)
    indonesian_score: float = _num(0.93, 0, 1, "Indonesian / Javanese spelling fold", _FOLD)
    onset_score: float = _num(0.86, 0, 1, "kh / sh / ch onset confusion", _FOLD)
    elision_score: float = _num(0.88, 0, 1, "Syllable elision", _FOLD)
    japanese_fold_score: float = _num(0.95, 0, 1, "Japanese romanisation fold", _FOLD)
    korean_fold_score: float = _num(0.90, 0, 1, "Korean romanisation fold", _FOLD)
    sino_korean_weight: float = _num(0.93, 0, 1, "Pinyin alternatives of a Hangul syllable (Chinese names in Korean)", _FOLD)
    indic_fold_score: float = _num(0.93, 0, 1, "Indic romanisation fold", _FOLD)
    loan_fold_score: float = _num(0.92, 0, 1, "Katakana loan-name skeleton", _FOLD)

    # --- learned transliteration models
    dictionary_weight: float = _num(0.97, 0, 1, "Weight of secondary spellings in the transliteration dictionaries", _MODEL)
    model_min: float = _num(0.60, 0, 1, "Token score where the learned model starts to count", _MODEL)
    model_max: float = _num(0.95, 0, 1, "Highest token score the learned model can give", _MODEL)
    model_lo: float = _num(-1.0, -9, 9, "Log-odds mapped to the lowest score", _MODEL)
    model_hi: float = _num(2.0, -9, 9, "Log-odds mapped to the highest score", _MODEL)

    # --- modes
    assignment: str = _choice("one-to-one", ("one-to-one", "classic"), "Monge-Elkan assignment: one-to-one, or classic many-to-one")
    entity_type: str = _choice("auto", ENTITY_TYPES, "What is being matched; auto detects legal forms and organisation words")

    # --- switches
    use_cantonese: bool = _flag(True, "Jyutping / Hong Kong candidate for Han names")
    use_surname_variants: bool = _flag(True, "Surname spelling variants (Cantonese, Hokkien, Wade-Giles)")
    use_lexicon: bool = _flag(True, "Name lexicon for Arabic, Cyrillic, Greek, Hebrew")
    use_nicknames: bool = _flag(True, "Nickname rule")
    use_phonetic: bool = _flag(True, "Phonetic fallback (Double Metaphone)")
    use_dialect_fold: bool = _flag(True, "Dialect-fold rule")
    drop_particles: bool = _flag(True, "Drop bin / binti / a/l particles")
    use_name_pack: bool = _flag(True, "Name reference pack (Wikidata / rigour equivalence classes; only spellings that the learned models do not link)")
    use_slavic: bool = _flag(True, "Cyrillic: multi-system romanisation alternates + Slavic name equivalents")
    use_patronymics: bool = _flag(True, "Patronymic awareness (set aside, conflicts capped)")
    repair_homoglyphs: bool = _flag(True, "Repair mixed Latin/Cyrillic look-alike letters")
    use_indic: bool = _flag(True, "Indic scripts: Brahmic transliteration, schwa deletion, initials, fold-key channel (9 scripts)")
    use_japanese: bool = _flag(True, "Japanese: kanji surname/given readings, kana Hepburn, mixed kanji+kana")
    use_han_readings: bool = _flag(True, "Han names also read as Korean (Hanja) and Vietnamese (Han-Viet); Korean fold channel")
    use_vietnamese: bool = _flag(True, "Vietnamese structure rule (given name = last syllable, middle optional)")
    use_loan_fold: bool = _flag(True, "Katakana foreign names: loan-word skeleton")
    use_latin_slavic: bool = _flag(True, "Latin-to-Latin Slavic spelling fold (Kowalczyk = Kovalchik)")
    use_conflicts: bool = _flag(True, "Conflicting words, numbers and father-son order lower the score")
    use_epithets: bool = _flag(True, "Regnal numbers (IV = 四世 = 4세), noble titles and epithets (Duke of ...)")
    use_kanji_variants: bool = _flag(True, "Japanese names written with simplified or old character forms")
    use_sino_korean: bool = _flag(True, "Hangul: Chinese names in Korean reading, unspaced foreign names")
    use_partial_names: bool = _flag(True, "Partial names: a single-token name matches a token of a longer name")
    use_chinese_model: bool = _flag(True, "Chinese against Latin names: learned spellings of every character, all evidence weighed")
    use_evidence_model: bool = _flag(True, "All other script pairs: learned spellings of every word and the rules weighed together")
    use_arabic_model: bool = _flag(True, "Arabic names: every Latin spelling is traced back to the Arabic words it stands for")
    use_variant_model: bool = _flag(True, "Latin names: learned spelling variants (Schneider = Snyder, but not Parker = Barker)")
    use_script_calibration: bool = _flag(True, "Per-script calibration of the final score (the raw score is kept)")
    use_muhammad: bool = _flag(True, "Muhammad / Md. / Mo. equal; a leading Muhammad is optional in names of 3+ tokens")
    use_indonesian: bool = _flag(True, "Indonesian / Javanese spelling fold (oe/dj/tj, Hendra = Hendro)")
    use_onset_confusion: bool = _flag(True, "kh / sh / ch onset confusion (Shaled = Khaled)")
    use_elision: bool = _flag(True, "Syllable elision (Yuliastanti = Yulianti)")
    use_han_foreign: bool = _flag(True, "Han transliterations of Western names: dictionary + learned syllable model")
    use_han_model: bool = _flag(True, "Unseen Han transliteration words: learned phonetic model (heuristic)")
    use_loan_foreign: bool = _flag(True, "Katakana / Hangul transliterations of Western names: dictionary + learned unit model")
    use_letter_dictionary: bool = _flag(True, "Arabic, Hebrew, Cyrillic: learned name dictionary")
    use_letter_model: bool = _flag(True, "Arabic, Hebrew, Cyrillic: learned letter model")
    use_loan_model: bool = _flag(True, "Unseen katakana / Hangul words: learned phonetic model (heuristic)")

    script_thresholds: dict = field(
        default_factory=lambda: dict(DEFAULT_SCRIPT_THRESHOLDS),
        metadata={"doc": "Per-script operating points used by use_script_calibration", "group": "Modes"})

    @property
    def given_weight(self):
        return round(1 - self.surname_weight, 10)

    def __post_init__(self):
        for f in fields(self):
            value, meta = getattr(self, f.name), f.metadata
            if "lo" in meta:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError(f"{f.name} must be a number, got {value!r}")
                if not meta["lo"] <= value <= meta["hi"]:
                    raise ValueError(f"{f.name} must be between {meta['lo']} and {meta['hi']}, got {value}")
            elif "choices" in meta:
                if value not in meta["choices"]:
                    raise ValueError(f"{f.name} must be one of {', '.join(meta['choices'])}; got {value!r}")
            elif f.name == "script_thresholds":
                if not isinstance(value, dict) or not all(isinstance(v, (int, float)) and 0 < v < 1 for v in value.values()):
                    raise ValueError("script_thresholds must map script names to numbers between 0 and 1")
            elif not isinstance(value, bool):
                raise ValueError(f"{f.name} must be true or false, got {value!r}")
        if self.grey_low > self.grey_high:
            raise ValueError("grey_low must not be greater than grey_high")
        if self.model_lo >= self.model_hi:
            raise ValueError("model_lo must be smaller than model_hi")

    # --- derivation and (de)serialisation
    def replace(self, **changes):
        self._check_names(changes)
        return dataclasses.replace(self, **changes)

    @classmethod
    def from_dict(cls, data):
        cls._check_names(data)
        return cls(**data)

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as fh:
            return cls.from_dict(json.load(fh))

    def to_dict(self):
        return dataclasses.asdict(self)

    def changed(self):
        """Only the settings that differ from the defaults."""
        default = type(self)()
        return {k: v for k, v in self.to_dict().items() if v != getattr(default, k)}

    @classmethod
    def _check_names(cls, names):
        unknown = sorted(set(names) - {f.name for f in fields(cls)})
        if unknown:
            raise ValueError("unknown setting(s): " + ", ".join(unknown))

    @classmethod
    def parse_value(cls, name, text):
        """Convert a command-line string to the type of setting *name*."""
        cls._check_names([name])
        meta = next(f.metadata for f in fields(cls) if f.name == name)
        if "lo" in meta:
            try:
                return float(text)
            except ValueError:
                raise ValueError(f"{name} must be a number, got {text!r}") from None
        if "choices" in meta:
            return text
        if name == "script_thresholds":
            return json.loads(text)
        low = text.strip().lower()
        if low in ("1", "true", "yes", "on"):
            return True
        if low in ("0", "false", "no", "off"):
            return False
        raise ValueError(f"{name} must be true or false, got {text!r}")
