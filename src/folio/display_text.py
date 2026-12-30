"""Display-only word-spacing repair for `mdna_extract`'s raw chunk text (Report 2's documented
pdfplumber word-merging quirk — "Cashandcashequivalents", "CONSOLIDATEDBALANCESHEETS", etc.).

This never touches stored or embedded text — only what a human reads in `folio search`/`trace`
output (and the hosted UI's equivalent). Changing the embedded text itself would re-open the
evaluation that picked pdfplumber over Docling for this exact trade-off (Report 1/2): pdfplumber
scores a real 66.7% Hit Rate@3 despite this cosmetic issue, beating Docling's clean-but-50.0% output.

Approach: `wordninja` (dictionary-frequency word segmentation, the standard fix for exactly this
"no-space" problem) applied only where it's safe to. Run blindly, wordninja also mangles real short
words and proper nouns it doesn't recognize — including names in this project's own data
(`Incyte` -> "In cyte", `Bancorp` -> "Ban corp", `Weis` -> "We is"). Two guards avoid that:

1. Only consider a letter-run for splitting once it's long enough (`_MIN_SPLITTABLE_LENGTH`) that a
   single genuine English word is implausible. Verified against this project's own real company/
   financial vocabulary (Bancorp, Incyte, securitization, reconciliation, subsidiaries, ...) — none
   of those are mis-split at this threshold. The real cost: a few short genuine merges
   ("Forthe" -> "For the") are left unfixed rather than risk a false split on a real short word.
2. Reject any split containing a fragment shorter than 3 characters unless it's a real short English
   word (the allowlist below) — this is what catches wordninja's forced, low-confidence splits on
   words it doesn't actually recognize.
"""

from __future__ import annotations

import re

import wordninja

_MIN_SPLITTABLE_LENGTH = 10

_SHORT_WORD_ALLOWLIST = frozenset(
    {
        "a", "an", "the", "of", "in", "on", "at", "to", "is", "as", "no", "or", "and", "for",
        "per", "net", "its", "it", "be", "by", "if", "us", "we", "do", "so", "up", "own", "end",
        "non",
    }
)

_LETTER_RUN_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)*")

# A letter directly followed by a digit ("December31") is unambiguous — real prose never does this.
_LETTER_THEN_DIGIT_RE = re.compile(r"(?<=[A-Za-z])(?=[0-9$])")
# A comma/period/semicolon directly followed by a letter, with no space, is always missing a space
# in real English (a comma before a digit is a thousands separator, e.g. "1,234" — untouched, since
# this only matches when a *letter* follows).
_PUNCT_THEN_LETTER_RE = re.compile(r"(?<=[,.;])(?=[A-Za-z])")
# A possessive curly apostrophe ("Stockholders’equity") glued straight to the next word — pdfplumber
# doesn't preserve a space after it. The straight apostrophe (') is handled differently, inside
# _LETTER_RUN_RE, since wordninja's own corpus understands it as part of a word (e.g. "'s").
_CURLY_APOSTROPHE_THEN_LETTER_RE = re.compile(r"(?<=[A-Za-z]\u2019)(?=[A-Za-z])")
# A digit directly followed by letters ("2022Assets") is also glue, *except* an ordinal suffix
# ("1st", "2nd", "3rd", "4th") or a unit directly after a number ("90days" is two merged words, but
# "2022" on its own followed by punctuation isn't this case at all since there's no following letter).
_ORDINAL_SUFFIXES = ("st", "nd", "rd", "th")
_DIGIT_THEN_LETTERS_RE = re.compile(r"(?<=[0-9])([A-Za-z]+)")


def _digit_then_letters_repl(match: re.Match[str]) -> str:
    letters = match.group(1)
    if letters.lower() in _ORDINAL_SUFFIXES:
        return letters
    return " " + letters


def _join_tokens(tokens: list[str]) -> str:
    out: list[str] = []
    for tok in tokens:
        # A bare trailing "s" is wordninja's own plural-suffix split (e.g. "originations" ->
        # ["origination", "s"]), same idea as the apostrophe case: re-attach, don't space it out.
        if tok == "'" or tok.startswith("'") or tok == "s":
            if out:
                out[-1] = out[-1] + tok
            else:
                out.append(tok)
        else:
            out.append(tok)
    return " ".join(out)


def _fix_run(run: str) -> str:
    if len(run) < _MIN_SPLITTABLE_LENGTH:
        return run
    tokens = wordninja.split(run)
    if len(tokens) < 2:
        return run
    for tok in tokens:
        bare = tok.lstrip("'")
        if bare == "s":
            continue  # plural suffix — always safe, reattached by _join_tokens
        if bare and len(bare) <= 2 and bare.lower() not in _SHORT_WORD_ALLOWLIST:
            return run  # looks like a forced, low-confidence split — leave the original alone
    return _join_tokens(tokens)


def reformat_display_text(text: str) -> str:
    """Repairs glued-together words in `text` for display. Safe no-op on already-correctly-spaced
    text (every token wordninja would touch is already short, or already space-separated)."""
    if not text:
        return text
    text = _LETTER_THEN_DIGIT_RE.sub(" ", text)
    text = _DIGIT_THEN_LETTERS_RE.sub(_digit_then_letters_repl, text)
    text = _PUNCT_THEN_LETTER_RE.sub(" ", text)
    text = _CURLY_APOSTROPHE_THEN_LETTER_RE.sub(" ", text)
    return _LETTER_RUN_RE.sub(lambda m: _fix_run(m.group(0)), text)
