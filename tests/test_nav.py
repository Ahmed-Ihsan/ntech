"""Tests for the grouped navigation bar."""

from ntech_builder.models import NAV_GROUPS, SECTIONS
from ntech_builder.nav import build_nav

EVERYTHING = {"home", "mine", "labs", "videos"} | {slug for _topic, slug, _name in SECTIONS}


def test_every_section_belongs_to_exactly_one_group():
    members = [member for _label, group in NAV_GROUPS for member in group]
    for _topic, slug, _name in SECTIONS:
        assert members.count(slug) == 1


def test_groups_in_order():
    assert [group.label for group in build_nav(EVERYTHING, None)] == [
        "الرئيسية",
        "خلاصتي",
        "الذكاء",
        "التطوير",
        "الأنظمة",
        "الأعمال",
        "تقنية عربية",
        "فيديو",
    ]


def test_marks_the_page_and_its_group():
    group = build_nav(EVERYTHING, "data")[2]
    assert (group.href, group.current) == ("sections/ai.html", "true")
    assert [(link.label, link.current) for link in group.links] == [
        ("الذكاء الاصطناعي", None),
        ("المختبرات", None),
        ("البيانات", "page"),
    ]


def test_a_single_present_member_needs_no_second_row():
    nav = build_nav({"home", "mobile"}, "mobile")
    assert [group.label for group in nav] == ["الرئيسية", "التطوير"]
    assert (nav[1].href, nav[1].current, nav[1].links) == ("sections/mobile.html", "page", [])
