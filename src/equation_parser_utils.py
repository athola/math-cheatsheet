"""Shared equation tokenizer used by equation_analyzer and etp_equations."""

from __future__ import annotations

_OPERATORS = "*◇⋄"  # asterisk, U+25C7 white diamond, U+22C4 diamond operator


def is_variable_name(token: str) -> bool:
    """A letter followed by letters or digits, such as ``x`` or ``x1``."""
    return token[:1].isalpha() and token.isalnum()


def tokenize_equation(s: str) -> list[str]:
    """Split an equation into variable names, ``*``, ``(``, ``)`` and ``=``.

    Every operator variant becomes ``*`` and whitespace is ignored. Any other
    character raises :class:`ValueError`: skipping it would turn the input into
    a different, valid equation and give a confident answer about the wrong law.
    """
    tokens: list[str] = []
    i = 0
    while i < len(s):
        c = s[i]
        if c.isspace():
            i += 1
        elif c in "()=":
            tokens.append(c)
            i += 1
        elif c in _OPERATORS:
            tokens.append("*")
            i += 1
        elif c.isalpha():
            j = i + 1
            while j < len(s) and s[j].isalnum():
                j += 1
            tokens.append(s[i:j])
            i = j
        else:
            raise ValueError(f"Unexpected character {c!r} at position {i} in {s!r}")
    return tokens
