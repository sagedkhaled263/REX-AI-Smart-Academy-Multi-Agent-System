import pytest

from src.agent5 import validators as v
from src.agent5.channels import get_spec
from src.agent5.schemas import Brief, CourseFacts

COURSE = CourseFacts(course_id="t1", title="Medical Coding Basics", audience="Nurses", level="Beginner",
                     total_hours=30, outcomes=["Assign ICD-10 codes", "Read a chart"],
                     module_titles=["Anatomy", "Coding Rules", "Practice Lab"], capstone="Code a chart",
                     framework="AHIMA", approved=True)
AR_COURSE = COURSE.model_copy(update={"title": "أساسيات الترميز الطبي", "outcomes": [], "module_titles": ["التشريح"],
                                      "capstone": "", "framework": None})


def brief(**kw) -> Brief:
    data = dict(course_id="t1", audience="Newly hired nurses", channels=["whatsapp", "email", "social_caption"],
                objective="registrations")
    data.update(kw)
    return Brief(**data)


def wa(body, **kw):
    return v.check_parts(get_spec("whatsapp"), {"BODY": body}, brief(**kw), COURSE)


GOOD = "Learn medical coding in 30 hours with hands-on practice. Built for newly hired nurses."


def test_a_clean_message_passes():
    assert wa(GOOD) == []


# ---------------------------------------------------------------- facts: numbers and dates
def test_numbers_from_the_course_facts_pass_and_invented_ones_fail():
    assert wa("Study 30 hours across 3 modules and assign ICD-10 codes.") == []
    out = wa("Join 500 nurses who already finished this course.")
    assert any("500" in p and "not in the course facts" in p for p in out)


def test_numbers_the_user_wrote_are_allowed():
    assert wa("Seats open for the March group at 1,500 EGP.", offer="1500 EGP, March group") == []
    assert wa("Pay 1500 EGP.", offer="1,500 EGP") == []


def test_arabic_digits_are_understood():
    out = v.check_parts(get_spec("whatsapp"), {"BODY": "تعلم الترميز الطبي خلال ٣٠ ساعة وسجل الآن في الدورة المتاحة"},
                        brief(language="ar"), COURSE)
    assert not any("number" in p for p in out)
    out = v.check_parts(get_spec("whatsapp"), {"BODY": "انضم إلى ٥٠٠ ممرضة تعلمن الترميز الطبي خلال دورتنا الجديدة"},
                        brief(language="ar"), COURSE)
    assert any("500" in p for p in out)


def test_dates_and_weekdays_are_invented_unless_the_user_gave_them():
    assert any("november" in p for p in wa("Classes start in November for nurses ready to learn coding."))
    assert any("friday" in p for p in wa("Register by Friday and learn medical coding with us."))
    assert wa("Classes start in November, join us.", offer="Starts in November") == []
    assert wa("Our team may help you learn medical coding step by step in 30 hours.") == []   # 'may' is a verb


# ---------------------------------------------------------------- claims
@pytest.mark.parametrize("text,needle", [
    ("We guarantee you will master coding in 30 hours.", "guaranteed"),
    ("Get a job offer after finishing the 30 hours.", "jobs"),
    ("A free course for nurses who want coding skills.", "free"),
    ("Enjoy a discount when you join the coding course.", "discounts"),
    ("Earn a certificate after the 30 hours of coding.", "certificate"),
    ("This course is accredited by AHIMA for nurses.", "accreditation"),
    ("The best course for nurses who want to learn coding.", "superlatives"),
    ("Our program is the best way to learn coding in 30 hours.", "superlatives"),
    ("Hurry, limited seats for the coding course.", "urgency"),
    ("Seats are filling fast for this coding course.", "urgency"),
])
def test_unprovable_claims_are_rejected(text, needle):
    assert any(needle in p for p in wa(text)), wa(text)


def test_ordinary_uses_of_best_are_not_claims():
    assert wa("Learn best practices for coding charts during 30 hours of practice.") == []


def test_a_claim_is_allowed_when_the_user_wrote_it():
    assert wa("Join our free workshop and learn medical coding basics in 30 hours.", offer="Free workshop") == []
    assert wa("Aligned with AHIMA guidance, this course teaches coding in 30 hours.") == []


def test_arabic_claims_are_rejected():
    for text in ["ندرس الترميز الطبي مع ضمان النجاح لجميع الممرضين الجدد", "مقاعد محدودة لدورة الترميز الطبي الجديدة",
                 "دورة معتمدة للترميز الطبي مناسبة للممرضين"]:
        out = v.check_parts(get_spec("whatsapp"), {"BODY": text}, brief(language="ar"), AR_COURSE)
        assert out, text


# ---------------------------------------------------------------- contacts, platforms, placeholders
def test_links_emails_and_domains_must_come_from_the_user():
    for text in ["Read more at https://andalusia.edu.eg/course today.", "Write to info@academy.com for coding.",
                 "Visit academy.com to learn coding in 30 hours."]:
        assert any("links or contact" in p for p in wa(text)), text
    assert wa("Register at https://andalusia.edu.eg/coding and learn coding in 30 hours.",
              cta="Register at https://andalusia.edu.eg/coding") == []


def test_unchosen_platforms_are_not_mentioned_but_chosen_ones_are_fine():
    assert any("Tiktok" in p for p in wa("Follow us on TikTok to learn medical coding in 30 hours."))
    assert wa("Reply on WhatsApp to learn medical coding in 30 hours.") == []
    only_wa = brief(channels=["whatsapp"])
    out = v.check_parts(get_spec("whatsapp"), {"BODY": "Find us on Instagram to learn coding."}, only_wa, COURSE)
    assert any("Instagram" in p for p in out)


def test_placeholders_are_rejected():
    for text in ["Register here: [LINK] and learn medical coding in 30 hours.", "Hello {name}, learn coding.",
                 "Learn coding with <your academy> in 30 hours.", "Details TBD for the coding course."]:
        assert any("placeholder" in p for p in wa(text)), text


# ---------------------------------------------------------------- form
def test_parts_required_unknown_and_length():
    spec = get_spec("email")
    out = v.check_parts(spec, {"SUBJECT": "x" * 80, "BODY": GOOD, "FOOTER": "hi"}, brief(), COURSE)
    assert any("PREVIEW: missing" in p for p in out)
    assert any("SUBJECT: 80 characters; the limit is 70" in p for p in out)
    assert any("Unexpected part 'FOOTER'" in p for p in out)


def test_cta_must_appear_word_for_word_in_whatsapp_and_email_bodies():
    out = wa(GOOD, cta="Reserve your seat")
    assert any("call to action exactly" in p and "Reserve your seat" in p for p in out)
    assert wa(GOOD + " Reserve   your SEAT.", cta="Reserve your seat") == []
    email = v.check_parts(get_spec("email"), {"SUBJECT": "Learn coding", "PREVIEW": "Start today", "BODY": GOOD},
                          brief(cta="Reserve your seat"), COURSE)
    assert any("call to action exactly" in p for p in email)
    social = v.check_parts(get_spec("social_caption"), {"BODY": GOOD}, brief(cta="Reserve your seat"), COURSE)
    assert not any("call to action" in p for p in social)       # only WhatsApp and email need it word for word


def test_hashtags():
    spec = get_spec("social_caption")
    ok = v.check_parts(spec, {"BODY": GOOD, "HASHTAGS": "#Coding #Nursing"}, brief(), COURSE)
    assert ok == []
    for tags in ["Coding Nursing", "#a #b #c #d #e #f", "# coding"]:
        out = v.check_parts(spec, {"BODY": GOOD, "HASHTAGS": tags}, brief(), COURSE)
        assert any("HASHTAGS" in p for p in out), tags
    assert v.check_parts(spec, {"BODY": GOOD}, brief(), COURSE) == []         # hashtags are optional


def test_language_is_checked_only_on_long_enough_text():
    arabic = "تعلم الترميز الطبي خلال دورة عملية مصممة للممرضين الجدد في المستشفيات"
    assert any("English" in p for p in wa(arabic))
    assert any("Arabic" in p for p in v.check_parts(get_spec("whatsapp"), {"BODY": GOOD}, brief(language="ar"), COURSE))
    assert wa("Learn coding") == []                                              # too short to judge
    mixed = "تعلم Medical Coding Basics خلال دورة عملية مصممة للممرضين الجدد في المستشفيات"
    assert not any("Arabic" in p for p in v.check_parts(get_spec("whatsapp"), {"BODY": mixed}, brief(language="ar"), COURSE))


def test_problems_are_not_repeated():
    out = wa("Hurry! Hurry! Hurry! Learn coding.")
    assert len(out) == len(set(out))


# ---------------------------------------------------------------- variations
def test_variation_count_and_duplicates():
    spec = get_spec("whatsapp")
    a, b = {"BODY": "Learn coding in 30 hours."}, {"BODY": "Build coding skills in 30 hours."}
    assert v.check_variations(spec, [a, b, {"BODY": "Practice coding for 30 hours."}]) == []
    assert any("exactly 3" in p for p in v.check_variations(spec, [a, b]))
    assert any("Variation 3 repeats variation 1" in p for p in v.check_variations(spec, [a, b, dict(a)]))


# ---------------------------------------------------------------- strategy
STRATEGY = ("Goal: raise registrations for Medical Coding Basics among newly hired nurses. "
            "Week 1-2: share the WhatsApp message with contacts and post the social captions. "
            "Week 3: send the email to people who showed interest. Measure replies and sign-ups each week, "
            "keep the best-performing variation, and retire the weakest one. Keep the tone practical. ") * 1


def test_strategy_allows_timing_advice_and_budget_percentages():
    assert v.check_strategy(STRATEGY, brief(), COURSE) == []
    split = STRATEGY + "Spend 60% on ads and 40% on content, within the 5,000 EGP budget."
    assert v.check_strategy(split, brief(budget=5000), COURSE) == []
    assert any("60" in p for p in v.check_strategy(split, brief(), COURSE))        # no budget given: no split
    assert any("4,000" in p or "4000" in p for p in
               v.check_strategy(STRATEGY + " Spend 4,000 EGP on ads.", brief(budget=5000), COURSE))


def test_strategy_rejects_invented_facts_and_other_platforms():
    out = v.check_strategy(STRATEGY + " Reach 10000 people on TikTok and guarantee sign-ups.", brief(), COURSE)
    assert any("10000" in p for p in out) and any("Tiktok" in p for p in out) and any("guaranteed" in p for p in out)


def test_strategy_length_limits():
    assert any("too short" in p for p in v.check_strategy("Post on WhatsApp.", brief(), COURSE))
    assert any("too long" in p for p in v.check_strategy("word " * 700, brief(), COURSE))


def test_list_numbering_in_a_strategy_is_not_an_invented_number():
    text = "1. Goal: more sign-ups for Medical Coding Basics.\n2. Share the WhatsApp message and the email.\n" + STRATEGY
    assert v.check_strategy(text, brief(), COURSE) == []
    


def test_numbers_that_only_point_at_variations_are_not_invented_facts():
    text = STRATEGY + " Send variation 1 to half of the contacts and variation 2 to the rest; compare option 1 and 2."
    assert v.check_strategy(text, brief(), COURSE) == []
    assert any("500" in p for p in v.check_strategy(STRATEGY + " Send 500 messages.", brief(), COURSE))