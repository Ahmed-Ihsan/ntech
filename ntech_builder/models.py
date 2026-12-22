"""Data models for the NTech magazine: stories, sections and issues."""

from dataclasses import dataclass, field
from datetime import date, datetime

SOURCE_NAMES: dict[str, str] = {
    "github": "GitHub",
    "hackernews": "Hacker News",
    "reddit": "Reddit",
    "arxiv": "arXiv",
    "producthunt": "Product Hunt",
    "rss": "RSS",
    "youtube": "YouTube",
    "devto": "dev.to",
    "lobsters": "Lobsters",
    "medium": "Medium",
    "news": "أخبار",
}

SECTIONS: list[tuple[str, str, str]] = [
    ("ai", "ai", "الذكاء الاصطناعي"),
    ("arabic", "arabic", "أخبار تقنية عربية"),
    ("security", "security", "الأمن الرقمي"),
    ("web", "web", "تطوير الويب"),
    ("mobile", "mobile", "تطبيقات الجوال"),
    ("hardware", "hardware", "الأجهزة والعتاد"),
    ("devops", "devops", "السحابة والبنية التحتية"),
    ("data", "data", "البيانات"),
    ("lang", "lang", "لغات البرمجة"),
    ("startups", "startups", "الشركات الناشئة والأعمال"),
    ("careers", "careers", "المسيرة المهنية"),
    (None, "misc", "منوعات تقنية"),
]


# Names short enough for every section to fit the navigation bar in one row.
SECTION_SHORT_NAMES: dict[str, str] = {
    "ai": "الذكاء الاصطناعي",
    "arabic": "تقنية عربية",
    "security": "الأمن الرقمي",
    "web": "الويب",
    "mobile": "الجوال",
    "hardware": "العتاد",
    "devops": "السحابة",
    "data": "البيانات",
    "lang": "البرمجة",
    "startups": "الأعمال",
    "careers": "المهنة",
    "misc": "منوعات",
}


# Two levels keep every page reachable without scrolling the bar sideways.
NAV_GROUPS: list[tuple[str, tuple[str, ...]]] = [
    ("الرئيسية", ("home",)),
    ("خلاصتي", ("mine",)),
    ("الذكاء", ("ai", "labs", "data")),
    ("التطوير", ("web", "mobile", "lang")),
    ("الأنظمة", ("security", "devops", "hardware")),
    ("الأعمال", ("startups", "careers", "misc")),
    ("تقنية عربية", ("arabic",)),
    ("فيديو", ("videos",)),
]


@dataclass
class Story:
    url: str
    title: str
    summary: str
    source: str
    section: str
    score: float
    raw_score: int
    first_seen: datetime
    translated: bool
    spark: list[int]
    change_pct: float | None
    trajectory: str
    confidence: float
    velocity: float
    source_label: str = ""
    image: str = ""
    # 0 when the size is unknown.
    image_width: int = 0

    @property
    def picture(self) -> str:
        """The editorial picture; GitHub's generated name cards are not one."""
        return "" if "opengraph.githubassets.com" in self.image else self.image

    @property
    def source_name(self) -> str:
        if self.source_label:
            return self.source_label
        return SOURCE_NAMES.get(self.source, self.source)

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "title": self.title,
            "summary": self.summary,
            "source": self.source,
            "source_label": self.source_label,
            "image": self.image,
            "image_width": self.image_width,
            "section": self.section,
            "score": self.score,
            "raw_score": self.raw_score,
            "first_seen": self.first_seen.isoformat(),
            "translated": self.translated,
            "spark": list(self.spark),
            "change_pct": self.change_pct,
            "trajectory": self.trajectory,
            "confidence": self.confidence,
            "velocity": self.velocity,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Story":
        data = dict(d)
        data["first_seen"] = datetime.fromisoformat(data["first_seen"])
        data["spark"] = list(data["spark"])
        return cls(**data)


@dataclass
class Video:
    url: str
    title: str
    channel: str
    image: str
    published: datetime
    views: int
    duration: int | None

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "title": self.title,
            "channel": self.channel,
            "image": self.image,
            "published": self.published.isoformat(),
            "views": self.views,
            "duration": self.duration,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Video":
        data = dict(d)
        data["published"] = datetime.fromisoformat(data["published"])
        return cls(**data)


@dataclass
class Section:
    slug: str
    name: str
    stories: list[Story]

    def to_dict(self) -> dict:
        return {
            "slug": self.slug,
            "name": self.name,
            "stories": [story.to_dict() for story in self.stories],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Section":
        return cls(
            slug=d["slug"],
            name=d["name"],
            stories=[Story.from_dict(story) for story in d["stories"]],
        )


@dataclass
class Issue:
    number: int
    date: date
    built_at: datetime
    breaking: Story | None
    lead: Story | None
    seconds: list[Story]
    latest: list[Story]
    radar: list[Story]
    feature: Story | None
    most_engaged: list[Story]
    dev_blogs: list[Story]
    sections: list[Section]
    videos: list[Video] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "number": self.number,
            "date": self.date.isoformat(),
            "built_at": self.built_at.isoformat(),
            "breaking": self.breaking.to_dict() if self.breaking else None,
            "lead": self.lead.to_dict() if self.lead else None,
            "seconds": [story.to_dict() for story in self.seconds],
            "latest": [story.to_dict() for story in self.latest],
            "radar": [story.to_dict() for story in self.radar],
            "feature": self.feature.to_dict() if self.feature else None,
            "most_engaged": [story.to_dict() for story in self.most_engaged],
            "dev_blogs": [story.to_dict() for story in self.dev_blogs],
            "sections": [section.to_dict() for section in self.sections],
            "videos": [video.to_dict() for video in self.videos],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Issue":
        return cls(
            number=d["number"],
            date=date.fromisoformat(d["date"]),
            built_at=datetime.fromisoformat(d["built_at"]),
            breaking=Story.from_dict(d["breaking"]) if d["breaking"] else None,
            lead=Story.from_dict(d["lead"]) if d["lead"] else None,
            seconds=[Story.from_dict(story) for story in d["seconds"]],
            latest=[Story.from_dict(story) for story in d["latest"]],
            radar=[Story.from_dict(story) for story in d["radar"]],
            feature=Story.from_dict(d["feature"]) if d["feature"] else None,
            most_engaged=[Story.from_dict(story) for story in d["most_engaged"]],
            dev_blogs=[Story.from_dict(story) for story in d["dev_blogs"]],
            sections=[Section.from_dict(section) for section in d["sections"]],
            # Issues frozen before the video tab existed have no "videos" key.
            videos=[Video.from_dict(video) for video in d.get("videos", [])],
        )
