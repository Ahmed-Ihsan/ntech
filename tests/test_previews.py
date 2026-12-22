import http.client
import struct

from conftest import make_item
from trend_radar.models import SourceType

from ntech_builder import previews

PAGE = "https://site.test/story"
PICTURE = "https://cdn.test/photo.jpg"
SUMMARY = "A long enough description of the story, written by its own publisher."


def png(width: int, height: int) -> bytes:
    header = struct.pack(">I4sII", 13, b"IHDR", width, height)
    return b"\x89PNG\r\n\x1a\n" + header + b"\x08\x06\x00\x00\x00"


def jpeg(width: int, height: int) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 4) + b"JF"
    frame = b"\xff\xc0" + struct.pack(">HBHH", 11, 8, height, width) + b"\x01\x01\x11\x00"
    return b"\xff\xd8" + app0 + frame


def webp(width: int, height: int) -> bytes:
    canvas = (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    return b"RIFF\x16\x00\x00\x00WEBPVP8X" + struct.pack("<I", 10) + b"\x00" * 4 + canvas


def page(image: str = "", description: str = "") -> bytes:
    tags = f'<meta property="og:image" content="{image}">' if image else ""
    if description:
        tags += f'<meta name="description" content="{description}">'
    return f"<html><head>{tags}</head><body></body></html>".encode()


def web(documents: dict[str, bytes]):
    calls: list[str] = []

    def fetch(url: str, limit: int) -> bytes:
        calls.append(url)
        if url not in documents:
            raise OSError("unreachable")
        return documents[url][:limit]

    return fetch, calls


def link(url: str = PAGE, **kw):
    return make_item(source=SourceType.HACKERNEWS, url=url, description="", **kw)


def test_image_size_reads_common_formats():
    for build in (png, jpeg, webp):
        assert previews.image_size(build(1200, 630)) == (1200, 630)
    assert previews.image_size(b"<svg></svg>") is None


def test_link_takes_picture_and_summary_from_its_page(tmp_path):
    item = link()
    fetch, _calls = web({PAGE: page(PICTURE, SUMMARY), PICTURE: png(1200, 630)})

    gained = previews.enrich([item], tmp_path / "p.json", fetch=fetch)

    assert gained == 1
    assert item.extra["image"] == PICTURE
    assert item.extra["image_width"] == 1200
    assert item.description == SUMMARY
    assert item.extra["preview_summary"] is True


def test_logos_and_small_pictures_are_not_used(tmp_path):
    square = link("https://a.test/1")
    tiny = link("https://a.test/2")
    logo = link("https://a.test/3")
    fetch, _calls = web(
        {
            square.url: page("https://cdn.test/square.png"),
            "https://cdn.test/square.png": png(3000, 3000),
            tiny.url: page("https://cdn.test/tiny.png"),
            "https://cdn.test/tiny.png": png(200, 100),
            logo.url: page("https://cdn.test/images/site-logo.png"),
            "https://cdn.test/images/site-logo.png": png(1200, 630),
        }
    )

    previews.enrich([square, tiny, logo], tmp_path / "p.json", fetch=fetch)

    assert [item.extra["image"] for item in (square, tiny, logo)] == ["", "", ""]


def test_fitting_feed_picture_needs_no_page_visit(tmp_path):
    item = make_item(source=SourceType.RSS, url=PAGE, description=SUMMARY)
    item.extra["image"] = PICTURE
    fetch, calls = web({PICTURE: jpeg(1600, 900)})

    previews.enrich([item], tmp_path / "p.json", fetch=fetch)

    assert calls == [PICTURE]
    assert (item.extra["image"], item.extra["image_width"]) == (PICTURE, 1600)
    assert item.description == SUMMARY


def test_repository_card_gives_way_to_the_authors_own_picture(tmp_path):
    repo = "https://github.com/owner/name"
    own = "https://repository-images.githubusercontent.com/1/abc"
    boilerplate = " Contribute to owner/name development by creating an account on GitHub."
    item = make_item(source=SourceType.GITHUB, url=repo, description="")
    plain = make_item(source=SourceType.GITHUB, url=f"{repo}-two", description="")
    card = "https://opengraph.githubassets.com/1/owner/name-two"
    fetch, calls = web(
        {
            repo: page(own, SUMMARY + boilerplate),
            own: png(1280, 640),
            plain.url: page(card),
            card: png(1200, 600),
        }
    )

    previews.enrich([item, plain], tmp_path / "p.json", fetch=fetch)

    assert item.extra["image"] == own
    assert item.description == SUMMARY
    assert plain.extra["image"] == ""
    assert card not in calls


def test_a_picture_shared_by_two_stories_is_a_site_card(tmp_path):
    first, second = link("https://a.test/1"), link("https://a.test/2")
    fetch, _calls = web(
        {first.url: page(PICTURE), second.url: page(PICTURE), PICTURE: png(1200, 630)}
    )

    previews.enrich([first, second], tmp_path / "p.json", fetch=fetch)

    assert first.extra["image"] == second.extra["image"] == ""


def test_next_build_reads_the_cache_and_drops_forgotten_links(tmp_path):
    documents = {PAGE: page(PICTURE, SUMMARY), PICTURE: png(1200, 630)}
    cache = tmp_path / "p.json"
    previews.enrich([link()], cache, fetch=web(documents)[0])
    fetch, calls = web(documents)
    again = link()

    previews.enrich([again], cache, fetch=fetch)

    assert calls == []
    assert again.extra["image"] == PICTURE
    assert again.description == SUMMARY

    previews.enrich([], cache, keep=lambda url: False, fetch=fetch)
    assert cache.read_text(encoding="utf-8") == "{}"


def test_unreachable_page_is_tried_again_next_time(tmp_path):
    item = link()
    cache = tmp_path / "p.json"

    gained = previews.enrich([item], cache, fetch=web({})[0])

    assert gained == 0
    assert item.extra["image"] == ""
    assert cache.read_text(encoding="utf-8") == "{}"


def test_only_public_web_addresses_are_fetched():
    for url in (
        "http://127.0.0.1/x",
        "http://192.168.1.10/x",
        "http://[::1]/x",
        "http://169.254.169.254/latest",
        "file:///etc/passwd",
        "ftp://93.184.216.34/x",
    ):
        assert not previews.is_public_url(url), url
    assert previews.is_public_url("https://93.184.216.34/x")


def test_addresses_with_arabic_text_are_sent_encoded():
    url = "https://site.test/خبر-جديد?وسم=تقنية&id=%20"

    encoded = previews.ascii_url(url)

    assert encoded.isascii()
    assert encoded.startswith("https://site.test/%D8%AE%D8%A8%D8%B1-")
    assert encoded.endswith("&id=%20")


def test_one_broken_page_never_stops_the_build(tmp_path):
    broken, fine = link("https://a.test/broken"), link("https://a.test/fine")
    fetch, _calls = web({fine.url: page(PICTURE, SUMMARY), PICTURE: png(1200, 630)})

    def flaky(url, limit):
        if url == broken.url:
            raise http.client.IncompleteRead(b"")
        return fetch(url, limit)

    previews.enrich([broken, fine], tmp_path / "p.json", fetch=flaky)

    assert broken.extra["image"] == ""
    assert fine.extra["image"] == PICTURE
