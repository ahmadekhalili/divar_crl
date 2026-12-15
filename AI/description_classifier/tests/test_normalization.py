import unicodedata

import pytest
from hazm import WordTokenizer

from src.features.vectorizers import feature_union
from src.preprocessing.normalize import normalize_char, normalize_word


@pytest.fixture
def settings(cfg):
    return cfg.params["normalization"]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("ي", "ی"),
        ("ك", "ک"),
        ("مَـالِك", "مالک"),
        ("مستَأجِر", "مستأجر"),
        ("می خواهم", "می‌خواهم"),
        ("میخواهم", "می‌خواهم"),
        ("خانه ها", "خانه‌ها"),
        ("123 ٤٥٦ ۷۸۹", "۱۲۳ ۴۵۶ ۷۸۹"),
        ("فروووووش", "فروش"),
        ("  مَـالِك \n نيستم  و  نمى‌فروشم ", "مالک نیستم و نمی‌فروشم"),
    ],
)
def test_word_normalization(raw, expected, settings):
    assert normalize_word(raw, settings) == expected


def test_hazm_tokenizer_in_pipeline(cfg, settings):
    vectorizer = feature_union(cfg.params, ("word",)).named_transformers["word"]
    assert vectorizer.token_pattern is None
    text = normalize_word("میخواهم ۱۲۳ متر، برای فروش!", settings)
    tokens = WordTokenizer(join_verb_parts=False).tokenize(text)
    assert vectorizer.build_tokenizer()(text) == tokens
    assert "می‌خواهم ۱۲۳" in vectorizer.build_analyzer()(text)


@pytest.mark.parametrize(
    "raw",
    [
        "🏘️👩‍💼✨✅",
        "• 🔥!!!،؛؟ | ... …",
        "فروووووش ــ کــــشیده",
        " \t\t   ABC  ",
        "الف\n\n\nب\n",
        "كی يک كى 123 ٤٥٦ ۷۸۹",
        "ا\u0654",
        "الف\r\n\r\nب\rج",
    ],
)
def test_character_only_nfc_and_lf(raw, settings):
    expected = unicodedata.normalize("NFC", raw).replace("\r\n", "\n").replace("\r", "\n")
    assert normalize_char(raw, settings) == expected


def test_character_format_survives_vectorization(cfg):
    raw = "  •🏘️👩‍💼\r\n\r\n  🔥!!!،؛؟ | ــ\t\tABC  ✨✅...كی"
    vectorizer = feature_union(cfg.params, ("char",)).named_transformers["char"]
    grams = set(vectorizer.build_analyzer()(raw))
    assert {"\n\n", "  ", "\t\t", "🔥!", "،؛؟", "👩‍💼", "ABC", "✨✅", "...", "كی"} <= grams


@pytest.mark.parametrize("number", ["09123456789", "۰۹۱۲-۳۴۵ ۶۷۸۹", "٠٩١٢٣٤٥٦٧٨٩"])
def test_number_masking_only_affects_words(settings, number):
    assert normalize_word(number, settings) == "phone"
    assert normalize_char(number, settings) == number
    settings["mask_numbers"] = False
    assert normalize_word("09123456789", settings) == "۰۹۱۲۳۴۵۶۷۸۹"
