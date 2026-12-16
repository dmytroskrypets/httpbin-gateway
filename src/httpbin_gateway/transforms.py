"""Content transformations applied to upstream bodies."""

import re

_TAG = re.compile(r"(<[^>]*>)")
_WORD_SO = re.compile(r"\bso\b", re.IGNORECASE)


def mark_so(html: str) -> str:
    """Wrap every standalone word "so" in ``#``: ``so`` -> ``#so#``, ``So`` -> ``#So#``.

    Only text between tags is touched, so markup and attribute values stay intact,
    and words that merely contain "so" ("also", "sober") are left alone.
    """
    # ``re.split`` with a capturing group puts the tags at the odd indices.
    return "".join(
        part if index % 2 else _WORD_SO.sub(r"#\g<0>#", part)
        for index, part in enumerate(_TAG.split(html))
    )
