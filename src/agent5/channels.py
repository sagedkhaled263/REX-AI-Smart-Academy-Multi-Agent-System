"""The channels Agent 5 can write for, defined as DATA. Adding a channel means adding one ChannelSpec to
SPECS: the prompt, the parser and the validators are all driven by these specs.

The character limits are OUR PICKS (short, readable copy), not official platform limits. Platforms change
their rules, so check Meta's and LinkedIn's current guidance before a real campaign."""
from __future__ import annotations

from dataclasses import dataclass

from .schemas import Brief, Channel


@dataclass(frozen=True)
class PartSpec:
    label: str                 # the label the writer must use, e.g. "SUBJECT"
    max_chars: int
    required: bool = True


@dataclass(frozen=True)
class ChannelSpec:
    key: str
    name: dict[str, str]       # shown to the user, per language
    description: str           # one sentence for the prompt
    variations: int            # how many alternatives to write (A/B testing)
    parts: tuple[PartSpec, ...]
    cta_in_body: bool = False  # the user's CTA text must appear word for word in the BODY part
    selectable: bool = True    # False = always produced (headlines, CTA options)

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(p.label for p in self.parts)


BODY, HASHTAGS = "BODY", "HASHTAGS"

SPECS: tuple[ChannelSpec, ...] = (
    ChannelSpec("social_caption",
                {"en": "Social media captions (Facebook / Instagram / LinkedIn)",
                 "ar": "منشورات التواصل الاجتماعي (فيسبوك / إنستغرام / لينكدإن)"},
                "A short organic social media caption that makes people curious about the course.",
                3, (PartSpec(BODY, 600), PartSpec(HASHTAGS, 120, required=False))),
    ChannelSpec("ad_copy",
                {"en": "Facebook / Instagram ad copy", "ar": "نصوص إعلانات فيسبوك / إنستغرام"},
                "Paid ad copy: a primary text, a punchy headline and a one-line description.",
                3, (PartSpec("PRIMARY_TEXT", 300), PartSpec("HEADLINE", 40), PartSpec("DESCRIPTION", 90))),
    ChannelSpec("linkedin_post",
                {"en": "LinkedIn post", "ar": "منشور لينكدإن"},
                "A professional LinkedIn post for working adults, written in a credible, practical tone.",
                2, (PartSpec(BODY, 1200), PartSpec(HASHTAGS, 100, required=False))),
    ChannelSpec("email",
                {"en": "Email marketing content", "ar": "محتوى البريد الإلكتروني التسويقي"},
                "A marketing email: subject line, preview text and a short body.",
                2, (PartSpec("SUBJECT", 70), PartSpec("PREVIEW", 100), PartSpec(BODY, 1500)), cta_in_body=True),
    ChannelSpec("whatsapp",
                {"en": "WhatsApp promotional message", "ar": "رسالة واتساب ترويجية"},
                "A short, friendly WhatsApp message with no formatting tricks.",
                3, (PartSpec(BODY, 400),), cta_in_body=True),
    # --- always produced -----------------------------------------------------------------------
    ChannelSpec("headlines",
                {"en": "Campaign headlines", "ar": "عناوين الحملة"},
                "Short campaign headlines that can be reused across channels.",
                5, (PartSpec("HEADLINE", 80),), selectable=False),
    ChannelSpec("cta_options",
                {"en": "Call-to-action options", "ar": "عبارات الدعوة لاتخاذ إجراء"},
                "Short call-to-action phrases the team can choose from.",
                3, (PartSpec("CTA", 40),), selectable=False),
)
_BY_KEY = {s.key: s for s in SPECS}
assert {c.value for c in Channel} <= set(_BY_KEY), "every Channel needs a ChannelSpec"


def get_spec(key: str) -> ChannelSpec:
    try:
        return _BY_KEY[key]
    except KeyError:
        raise KeyError(f"Unknown channel '{key}'.") from None


def options(language: str = "en") -> list[tuple[str, str]]:
    """(key, label) for every channel the user can choose, in display order. Used by the form and the chat."""
    return [(s.key, s.name[language]) for s in SPECS if s.selectable]


def plan(brief: Brief) -> list[ChannelSpec]:
    """What to write for this brief: the chosen channels in display order, then headlines, then CTA options.
    CTA options are skipped when the user already gave a CTA (our pick: do not second-guess their wording)."""
    chosen = {c.value for c in brief.channels}
    specs = [s for s in SPECS if s.selectable and s.key in chosen]
    specs.append(get_spec("headlines"))
    if brief.cta is None:
        specs.append(get_spec("cta_options"))
    return specs