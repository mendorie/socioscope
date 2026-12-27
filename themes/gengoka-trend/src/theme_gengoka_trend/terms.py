"""Counting rule for the target word (design/themes/gengoka-trend.md 「用語と数え方」). Pure."""

TARGET = "言語化"
# 「多言語化」 etc. are about translation / localisation, not the word under study.
EXCLUDED_PREFIXES: frozenset[str] = frozenset("多二三複単他両異")
COMPARISON_TERMS: tuple[str, ...] = ("見える化", "可視化", "メタ認知", "自己肯定感")
# 第 4 段の「1分で」「3分で」: 直前がこの文字なら別の数（「11分で」「二十一分で」）なので数えない。
DIGITS: frozenset[str] = frozenset("0123456789０１２３４５６７８９一二三四五六七八九十")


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
    return counts_unless_preceded_by(title, TARGET, EXCLUDED_PREFIXES)


def counts_unless_preceded_by(title: str, term: str, excluded: frozenset[str]) -> bool:
    """True when at least one occurrence of *term* does not come right after an *excluded* char."""
    return any(c not in excluded for c in preceding_chars(title, term))
