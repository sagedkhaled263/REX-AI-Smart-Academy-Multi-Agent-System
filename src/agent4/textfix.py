"""Small text clean-ups shared by the builder (model text) and the renderer (everything, including
course data that came from Agent 3)."""
_ODD_CHARS = str.maketrans({"\u2011": "-", "\u2010": "-", "\u2012": "-", "\u00a0": " ", "\u202f": " ", "\u2009": " "})


def normalize_text(text: str) -> str:
    """Non-breaking hyphens and special spaces are replaced by plain ones: several PDF fonts have no
    glyph for U+2011 and print a box or an underscore instead."""
    return text.translate(_ODD_CHARS)