"""Section classification tables: keywords per section plus multi-word/Arabic phrases."""

from trend_radar.core import TrendRadar

# Copied (never mutated) from Trend Radar so section classification is owned
# here and can cover sections Trend Radar does not know about.
SECTION_KEYWORDS: dict[str, set[str]] = {
    topic: set(keywords) for topic, keywords in TrendRadar.TOPIC_KEYWORDS.items()
}

SECTION_KEYWORDS["ai"].update({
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
})

SECTION_KEYWORDS["security"].update({
    "ransomware",
    "phishing",
    "breach",
    "spyware",
    "botnet",
    "ddos",
    "backdoor",
    "infostealer",
    "malware",
    "zero-day",
})

SECTION_KEYWORDS["mobile"].update({"iphone", "ipad", "pixel", "samsung", "galaxy"})

SECTION_KEYWORDS["hardware"] = {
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
}

SECTION_KEYWORDS["startups"] = {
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
}

SECTION_KEYWORDS["careers"] = {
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
}

# Multi-word English phrases and Arabic phrases; matched as substrings.
SECTION_PHRASES: dict[str, list[str]] = {
    "ai": [
        "hugging face",
        "language model",
        "coding agent",
        "الذكاء الاصطناعي",
        "ذكاء اصطناعي",
        "نموذج لغوي",
    ],
    "security": [
        "data breach",
        "supply chain attack",
        "اختراق",
        "ثغرة",
        "أمن سيبراني",
        "برمجيات خبيثة",
        "تصيد",
    ],
    "mobile": ["أندرويد", "آيفون", "هاتف"],
    "hardware": ["معالج", "رقاقة", "شريحة"],
    "startups": [
        "series a",
        "series b",
        "series c",
        "series d",
        "y combinator",
        "تمويل",
        "استحواذ",
        "شركة ناشئة",
    ],
    "careers": [
        "job search",
        "system design interview",
        "وظيفة",
        "وظائف",
        "مقابلة عمل",
        "رواتب",
    ],
}
