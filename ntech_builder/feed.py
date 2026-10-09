"""RSS 2.0 feed for the current issue."""

from datetime import UTC, datetime
from email.utils import format_datetime
from xml.etree import ElementTree as ET

from ntech_builder.config import Config
from ntech_builder.models import Issue

CHANNEL_DESCRIPTION = "مجلة التقنية العربية"


def _rfc822(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return format_datetime(value)


def build_feed(issue: Issue, cfg: Config) -> str:
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = cfg.title
    ET.SubElement(channel, "link").text = cfg.base_url or "./"
    ET.SubElement(channel, "description").text = CHANNEL_DESCRIPTION
    ET.SubElement(channel, "language").text = "ar"

    seen: set[str] = set()
    for section in issue.sections:
        for story in section.stories:
            if story.url in seen:
                continue
            seen.add(story.url)
            item = ET.SubElement(channel, "item")
            ET.SubElement(item, "title").text = story.title
            ET.SubElement(item, "link").text = story.url
            ET.SubElement(item, "description").text = story.summary
            ET.SubElement(item, "guid", {"isPermaLink": "true"}).text = story.url
            ET.SubElement(item, "pubDate").text = _rfc822(story.first_seen)

    body = ET.tostring(rss, encoding="unicode")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + body + "\n"
