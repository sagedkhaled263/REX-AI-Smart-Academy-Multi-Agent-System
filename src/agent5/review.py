"""What a human reviewer can change by hand. Pure functions: a Campaign goes in, a new Campaign comes out.

An edit is never rejected for being 'wrong'. It is re-checked by the SAME validators as model output and the
result is stored as warnings, so a person cannot sneak an invented claim past the approval gate either."""
from __future__ import annotations

from . import validators
from .channels import get_spec
from .parser import clean_markdown
from .schemas import Campaign


def edit_part(campaign: Campaign, channel: str, variation: int, label: str, text: str) -> Campaign:
    """Replace one part (e.g. BODY) of one variation (1-based). Blank text removes the part."""
    new = campaign.model_copy(deep=True)
    content = next((c for c in new.channels if c.channel == channel), None)
    if content is None:
        raise ValueError(f"There is no '{channel}' content in this campaign.")
    if not 1 <= variation <= len(content.variations):
        raise ValueError(f"'{channel}' has {len(content.variations)} variation(s); there is no variation {variation}.")
    spec = get_spec(channel)
    label = label.strip().upper()
    if label not in spec.labels:
        raise ValueError(f"'{label}' is not a part of {spec.name['en']}. Parts: {', '.join(spec.labels)}.")
    item = content.variations[variation - 1]
    text = text.strip()
    if text:
        item.parts[label] = text
    else:
        item.parts.pop(label, None)
    item.warnings = validators.check_parts(spec, item.parts, new.brief, new.course)
    content.warnings = validators.check_variations(spec, [v.parts for v in content.variations])
    return new


def edit_strategy(campaign: Campaign, text: str) -> Campaign:
    new = campaign.model_copy(deep=True)
    new.strategy.text = clean_markdown(text)
    new.strategy.warnings = validators.check_strategy(new.strategy.text, new.brief, new.course)
    return new