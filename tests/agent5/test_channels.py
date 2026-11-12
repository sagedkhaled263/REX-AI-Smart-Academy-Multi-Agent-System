import pytest

from src.agent5 import channels as ch
from src.agent5.schemas import Brief, Channel, Objective


def brief(**kw) -> Brief:
    data = dict(course_id="t1", audience="Newly hired nurses", channels=["whatsapp"], objective="registrations")
    data.update(kw)
    return Brief(**data)


def test_every_channel_choice_has_a_spec_and_a_name_in_both_languages():
    for channel in Channel:
        spec = ch.get_spec(channel.value)
        assert spec.selectable and spec.name["en"] and spec.name["ar"]


def test_specs_are_internally_consistent():
    keys = [s.key for s in ch.SPECS]
    assert len(keys) == len(set(keys))
    for s in ch.SPECS:
        assert s.variations >= 1 and s.parts and s.description
        assert len(set(s.labels)) == len(s.labels) and all(l == l.upper() for l in s.labels)
        assert all(p.max_chars > 0 for p in s.parts)
        if s.cta_in_body:
            assert ch.BODY in s.labels                    # there must be a body to put the CTA in
        assert any(p.required for p in s.parts)


def test_options_follow_display_order_and_hide_the_always_on_content():
    en = ch.options("en")
    assert [k for k, _ in en] == ["social_caption", "ad_copy", "linkedin_post", "email", "whatsapp"]
    assert ch.options("ar")[4] == ("whatsapp", "رسالة واتساب ترويجية")


def test_plan_adds_headlines_and_cta_options_when_no_cta_was_given():
    assert [s.key for s in ch.plan(brief(channels=["email", "social_caption"]))] == \
        ["social_caption", "email", "headlines", "cta_options"]


def test_plan_skips_cta_options_when_the_user_gave_a_cta():
    assert [s.key for s in ch.plan(brief(cta="Register today"))] == ["whatsapp", "headlines"]


def test_unknown_channel_is_an_error():
    with pytest.raises(KeyError, match="Unknown channel"):
        ch.get_spec("tiktok")


def test_whatsapp_and_email_must_contain_the_cta_the_others_need_not():
    assert {s.key for s in ch.SPECS if s.cta_in_body} == {"email", "whatsapp"}