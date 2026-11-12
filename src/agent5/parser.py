"""Turns the model's labelled text into data. The model is asked for:

    ### 1
    SUBJECT: ...
    BODY: ...
    ### 2
    ...

Models do not always obey exactly, so the parser is forgiving about decoration (bold labels, 'Variation 2:'
headers, a missing header between variations, an introduction line) and strict about content: only labels
that belong to the channel are accepted. The validators judge the content afterwards."""
from __future__ import annotations

import re

from .channels import ChannelSpec

MULTILINE_LABELS = {"BODY", "PRIMARY_TEXT"}        # the other parts are single lines
_HEADER = re.compile(r"^\W*(?:variation|option|version|#+)?\s*(\d+)\W*$", re.IGNORECASE)
_FENCE = re.compile(r"^\s*```\w*\s*$")
_DECOR = "*_`> \t"


def _clean_value(text: str) -> str:
    text = text.strip().strip(_DECOR).strip()
    if len(text) >= 2 and text[0] in "\"“«" and text[-1] in "\"”»":
        text = text[1:-1].strip()
    return text


def parse_variations(raw: str, spec: ChannelSpec) -> list[dict[str, str]]:
    """The variations found in `raw`, in order. Each is {label: text}. May be empty."""
    labels = {label.upper(): label for label in spec.labels}
    label_line = re.compile(r"^[\s#>*_`\-]*(" + "|".join(map(re.escape, labels)) + r")[\s*_`]*[:：][\s*_`]*(.*)$",
                            re.IGNORECASE)
    variations: list[dict[str, list[str]]] = []
    current: dict[str, list[str]] | None = None
    label: str | None = None

    for line in raw.splitlines():
        if _FENCE.match(line):
            continue
        m = label_line.match(line)
        if m:
            label = labels[m.group(1).upper()]
            if current is None or label in current:          # a repeated label means a new variation began
                current = {}
                variations.append(current)
            current[label] = [m.group(2)]
            continue
        if _HEADER.match(line.strip()) and line.strip():
            current, label = {}, None
            variations.append(current)
            continue
        if current is not None and label is not None:
            current[label].append(line)                      # continuation of a multi-line part

    result = []
    for variation in variations:
        parts = {}
        for lab, lines in variation.items():
            if lab in MULTILINE_LABELS:
                text = _clean_value("\n".join(lines))
                text = re.sub(r"\n{3,}", "\n\n", text)
            else:
                text = _clean_value(" ".join(" ".join(lines).split()))
            if text:
                parts[lab] = text
        if parts:
            result.append(parts)
    return result


def clean_markdown(raw: str) -> str:
    """For the strategy: drop code fences and surrounding whitespace, keep the Markdown."""
    return "\n".join(line for line in raw.splitlines() if not _FENCE.match(line)).strip()