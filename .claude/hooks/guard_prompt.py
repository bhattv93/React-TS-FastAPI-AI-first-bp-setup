"""UserPromptSubmit hook: stop a prompt that holds a secret or personal data from reaching the model.

ADR-0009 says never to put secrets, PII, production data or customer-confidential material into
prompts. An instruction file is advisory; this hook is deterministic. Exit code 2 blocks the prompt and
erases it from the context, and the reason on stderr is shown to the person who typed it.

This is a guard rail, not a boundary. It matches well-known token shapes, so a secret that is
re-encoded, split across lines or shaped unusually passes. gitleaks in pre-commit and CI is the
backstop for anything that reaches a file. Email addresses are not matched on purpose: they appear in
harmless examples so often that blocking them would train people to ignore the hook.

The message names the kind of thing found and never repeats it. Standard library only.
"""

import json
import re
import sys

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    (
        "GitHub token",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b"),
    ),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("API key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    (
        "JSON web token",
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{10,}"),
    ),
    (
        "credential assignment",
        re.compile(
            r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?key|token)\b"
            r"\s*[:=]\s*[\"']?[A-Za-z0-9/+_\-]{16,}"
        ),
    ),
)
CARD = re.compile(r"\b(?:\d[ -]?){14,15}\d\b")
SSN = re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")


def _luhn(digits: str) -> bool:
    """Return whether a digit string passes the Luhn checksum that real card numbers satisfy.

    Parameters
    ----------
    digits : str
        Digits only.

    Returns
    -------
    bool
        ``True`` when the checksum holds.
    """
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2 == 1:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def find_sensitive(text: str) -> list[str]:
    """List the kinds of secret or personal data a prompt appears to contain.

    Parameters
    ----------
    text : str
        The prompt.

    Returns
    -------
    list[str]
        Each kind once, in a fixed order. Never the matched text itself.
    """
    kinds = [kind for kind, pattern in PATTERNS if pattern.search(text)]
    if any(_luhn(re.sub(r"\D", "", m.group())) for m in CARD.finditer(text)):
        kinds.append("payment card number")
    if SSN.search(text):
        kinds.append("US social security number")
    return kinds


def main() -> int:
    """Read the hook payload from stdin and block a prompt that holds sensitive data.

    Returns
    -------
    int
        ``2`` to block the prompt, ``0`` to let it through.
    """
    try:
        payload = json.load(sys.stdin.buffer)  # UTF-8, not the locale
    except ValueError:  # bad JSON or bad bytes
        return 0  # not our payload; never block on a parse problem
    if not isinstance(payload, dict):
        return 0  # not a prompt payload; never block on a shape problem
    kinds = find_sensitive(str(payload.get("prompt") or ""))
    if not kinds:
        return 0
    print(
        "Blocked by repository policy (ADR-0009): the prompt looks like it contains "
        f"{', '.join(kinds)}. Nothing was sent to the model. Remove it or replace it with a "
        "placeholder, then send the prompt again.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
