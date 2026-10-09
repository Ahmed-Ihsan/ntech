"""Tests for ntech_builder.keywords."""

from trend_radar.core import TrendRadar

from ntech_builder.keywords import SECTION_KEYWORDS, SECTION_PHRASES


def test_keywords_copy_trend_radar_sets_without_mutating_them():
    before = {topic: set(words) for topic, words in TrendRadar.TOPIC_KEYWORDS.items()}
    assert all(SECTION_KEYWORDS[topic] >= words for topic, words in before.items())
    assert all(
        SECTION_KEYWORDS[topic] is not TrendRadar.TOPIC_KEYWORDS[topic] for topic in before
    )
    assert TrendRadar.TOPIC_KEYWORDS == before


def test_new_sections_have_keywords():
    for topic in ("hardware", "startups", "careers"):
        assert SECTION_KEYWORDS[topic]
    assert SECTION_KEYWORDS.get("arabic", set()) == set()


def test_ai_additions():
    for keyword in (
        "deepseek",
        "gemini",
        "mistral",
        "qwen",
        "chatgpt",
        "gpt-4",
        "gpt-5",
        "whisper",
        "huggingface",
        "inference",
        "multimodal",
        "fine-tuning",
        "prompt",
        "sora",
    ):
        assert keyword in SECTION_KEYWORDS["ai"], keyword


def test_security_additions():
    for keyword in (
        "ransomware",
        "phishing",
        "breach",
        "spyware",
        "botnet",
        "ddos",
        "backdoor",
        "infostealer",
    ):
        assert keyword in SECTION_KEYWORDS["security"], keyword


def test_mobile_additions():
    for keyword in ("iphone", "ipad", "pixel", "samsung", "galaxy"):
        assert keyword in SECTION_KEYWORDS["mobile"], keyword


def test_hardware_keywords():
    for keyword in (
        "chip",
        "chips",
        "cpu",
        "gpu",
        "nvidia",
        "amd",
        "intel",
        "risc-v",
        "semiconductor",
        "tsmc",
        "processor",
        "snapdragon",
        "qualcomm",
        "macbook",
        "laptop",
        "keyboard",
        "hardware",
        "raspberry",
        "ssd",
    ):
        assert keyword in SECTION_KEYWORDS["hardware"], keyword


def test_startups_keywords():
    for keyword in (
        "startup",
        "funding",
        "raises",
        "raised",
        "valuation",
        "ipo",
        "acquisition",
        "acquires",
        "acquired",
        "layoffs",
        "investors",
        "unicorn",
        "founder",
        "founders",
        "vc",
    ):
        assert keyword in SECTION_KEYWORDS["startups"], keyword


def test_careers_keywords():
    for keyword in (
        "job",
        "jobs",
        "interview",
        "interviews",
        "salary",
        "salaries",
        "hiring",
        "career",
        "careers",
        "resume",
        "recruiter",
        "burnout",
    ):
        assert keyword in SECTION_KEYWORDS["careers"], keyword


def test_phrases_present():
    assert "hugging face" in SECTION_PHRASES["ai"]
    assert "language model" in SECTION_PHRASES["ai"]
    assert "coding agent" in SECTION_PHRASES["ai"]
    assert SECTION_PHRASES["ai"][-3:] == ["الذكاء الاصطناعي", "ذكاء اصطناعي", "نموذج لغوي"]
    assert "data breach" in SECTION_PHRASES["security"]
    assert "supply chain attack" in SECTION_PHRASES["security"]
    for phrase in ("اختراق", "ثغرة", "أمن سيبراني", "برمجيات خبيثة", "تصيد"):
        assert phrase in SECTION_PHRASES["security"], phrase
    for phrase in ("أندرويد", "آيفون", "هاتف"):
        assert phrase in SECTION_PHRASES["mobile"], phrase
    for phrase in ("معالج", "رقاقة", "شريحة"):
        assert phrase in SECTION_PHRASES["hardware"], phrase
    for phrase in ("series a", "series b", "series c", "series d", "y combinator"):
        assert phrase in SECTION_PHRASES["startups"], phrase
    for phrase in ("تمويل", "استحواذ", "شركة ناشئة"):
        assert phrase in SECTION_PHRASES["startups"], phrase
    assert "job search" in SECTION_PHRASES["careers"]
    assert "system design interview" in SECTION_PHRASES["careers"]
    for phrase in ("وظيفة", "وظائف", "مقابلة عمل", "رواتب"):
        assert phrase in SECTION_PHRASES["careers"], phrase
