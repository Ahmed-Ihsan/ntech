"""Tests for the NTech feed reader; no network."""

import gzip
from datetime import UTC, datetime, timedelta

from trend_radar.models import SourceType

from ntech_builder.config import Feed
from ntech_builder.feeds import fetch_feeds

NOW = datetime(2026, 10, 9, 12, tzinfo=UTC)
LONG = "Sentence about a release. " * 40

RSS = f"""<?xml version="1.0"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"
     xmlns:media="http://search.yahoo.com/mrss/"><channel>
<item><title>Older</title><link>https://site.test/old</link>
  <pubDate>Wed, 07 Oct 2026 10:00:00 GMT</pubDate>
  <description>Short one.</description>
  <enclosure url="https://cdn.test/old.jpg" type="image/jpeg"/></item>
<item><title>Newer</title><link>/new</link>
  <pubDate>Thu, 08 Oct 2026 10:00:00 GMT</pubDate>
  <content:encoded><![CDATA[<p>{LONG}</p><img src="https://cdn.test/body.png">]]></content:encoded></item>
<item><title>Ancient</title><link>https://site.test/ancient</link>
  <pubDate>Tue, 01 Sep 2026 10:00:00 GMT</pubDate></item>
<item><title>Script link</title><link>javascript:alert(1)</link></item>
</channel></rss>"""

ATOM = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">
<entry><title>Atom story</title>
  <link rel="self" href="https://site.test/self"/>
  <link rel="alternate" href="https://site.test/atom"/>
  <updated>2026-10-09T08:00:00Z</updated>
  <media:thumbnail url="https://cdn.test/thumb.jpg"/>
  <content type="html">&lt;p&gt;Body &amp;amp; more&lt;/p&gt;</content></entry>
</feed>"""


def _fetch(documents: dict[str, str], feeds=None, limit=8, rsshub="http://hub.test:1201"):
    seen = []

    def download(url):
        seen.append(url)
        if url not in documents:
            raise OSError("boom")
        return documents[url].encode()

    feeds = feeds or [Feed(name="Site", url="https://site.test/feed", tier="a")]
    max_ages = {"a": timedelta(days=7), "b": timedelta(hours=72)}
    items, errors = fetch_feeds(feeds, limit, rsshub, NOW, max_ages, download=download)
    return items, errors, seen


def test_rss_entries_are_newest_first_and_recent_only():
    items, errors, _ = _fetch({"https://site.test/feed": RSS})

    assert [item.title for item in items] == ["Newer", "Older"]
    assert [item.extra["rank"] for item in items] == [0, 1]
    assert errors == []


def test_item_carries_clean_summary_image_and_metadata():
    items, _, _ = _fetch({"https://site.test/feed": RSS})
    newer = items[0]

    assert newer.source is SourceType.RSS
    assert newer.url == "https://site.test/new"
    assert "<" not in newer.description
    assert 200 < len(newer.description) <= 301
    assert newer.description.endswith("…")
    assert newer.extra["image"] == "https://cdn.test/body.png"
    assert (newer.extra["feed"], newer.extra["tier"], newer.extra["lang"]) == ("Site", "a", "en")
    assert newer.extra["published"] == "2026-10-08T10:00:00+00:00"
    assert items[1].extra["image"] == "https://cdn.test/old.jpg"


def test_atom_uses_alternate_link_thumbnail_and_unescaped_text():
    items, _, _ = _fetch({"https://site.test/feed": ATOM})

    assert [(i.url, i.description, i.extra["image"]) for i in items] == [
        ("https://site.test/atom", "Body & more", "https://cdn.test/thumb.jpg")
    ]


def test_limit_applies_after_sorting():
    items, _, _ = _fetch({"https://site.test/feed": RSS}, limit=1)

    assert [item.title for item in items] == ["Newer"]


def test_rsshub_route_resolves_against_configured_instance():
    feeds = [Feed(name="Lab", url="rsshub:/lab/news")]
    items, errors, seen = _fetch({"http://hub.test:1201/lab/news": ATOM}, feeds=feeds)

    assert seen == ["http://hub.test:1201/lab/news"]
    assert [item.extra["feed"] for item in items] == ["Lab"]
    assert errors == []


def test_links_back_to_rsshub_are_dropped():
    feeds = [Feed(name="Lab", url="rsshub:/lab/news")]
    document = RSS.replace("https://site.test/old", "http://hub.test:1201/old")
    items, _, _ = _fetch({"http://hub.test:1201/lab/news": document}, feeds=feeds)

    assert "Older" not in [item.title for item in items]


def test_one_broken_feed_does_not_stop_the_others():
    feeds = [
        Feed(name="Gone", url="https://gone.test/feed"),
        Feed(name="Garbage", url="https://bad.test/feed"),
        Feed(name="Site", url="https://site.test/feed"),
    ]
    documents = {"https://bad.test/feed": "<html>nope", "https://site.test/feed": ATOM}

    items, errors, _ = _fetch(documents, feeds=feeds)

    assert [item.title for item in items] == ["Atom story"]
    assert [error.split(":")[0] for error in errors] == ["feed Gone", "feed Garbage"]


def test_age_window_follows_the_feed_tier():
    old = RSS.replace("Wed, 07 Oct 2026", "Sun, 04 Oct 2026")
    documents = {"https://site.test/feed": old}

    primary, _, _ = _fetch(documents, feeds=[Feed(name="S", url="https://site.test/feed", tier="a")])
    general, _, _ = _fetch(documents, feeds=[Feed(name="S", url="https://site.test/feed", tier="b")])

    assert "Older" in [item.title for item in primary]
    assert "Older" not in [item.title for item in general]


def test_compressed_response_is_read_even_when_unasked_for():
    def download(url):
        return gzip.compress(ATOM.encode())

    items, errors = fetch_feeds(
        [Feed(name="Zip", url="https://zip.test/feed")],
        8,
        "http://hub.test",
        NOW,
        {"b": timedelta(hours=72)},
        download=download,
    )

    assert [item.title for item in items] == ["Atom story"]
    assert errors == []


def test_publisher_boilerplate_is_left_out_of_summaries():
    body = (
        "<p>كلمة المرور التي تدخل بها إلى حسابك المصرفي محمية بأقفال رياضية [&#8230;] "
        '<a href="https://zip.test/a">أكمل القراءة</a></p>'
        '<p>The post <a href="https://zip.test/a">ثغرة في أقفال الإنترنت</a> appeared first on '
        '<a href="https://zip.test">عرب هاردوير</a>.</p>'
    )
    feed = (
        '<?xml version="1.0"?><rss version="2.0"><channel><item><title>T</title>'
        f"<link>https://zip.test/a</link><description><![CDATA[{body}]]></description>"
        "</item></channel></rss>"
    )

    items, _errors, _ = _fetch(
        {"https://zip.test/feed": feed},
        feeds=[Feed(name="Z", url="https://zip.test/feed")],
    )

    assert items[0].description.endswith("رياضية")
    assert "appeared first" not in items[0].description
    assert "أكمل القراءة" not in items[0].description
