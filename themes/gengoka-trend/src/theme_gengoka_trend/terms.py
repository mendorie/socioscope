"""Counting rule for the target word (design/themes/gengoka-trend.md 「用語と数え方」). Pure."""

TARGET = "言語化"
# 「多言語化」 etc. are about translation / localisation, not the word under study.
EXCLUDED_PREFIXES: frozenset[str] = frozenset("多二三複単他両異")
COMPARISON_TERMS: tuple[str, ...] = ("見える化", "可視化", "メタ認知", "自己肯定感")


def preceding_chars(title: str, term: str = TARGET) -> list[str]:
    """The character right before each occurrence of *term* ("" at the start of the title)."""
    out: list[str] = []
    i = title.find(term)
    while i != -1:
        out.append(title[i - 1] if i > 0 else "")
        i = title.find(term, i + 1)
    return out


def counts_as_target(title: str) -> bool:
    """True when the title has at least one occurrence of 言語化 that is not 多言語化 etc."""
    return any(c not in EXCLUDED_PREFIXES for c in preceding_chars(title))
