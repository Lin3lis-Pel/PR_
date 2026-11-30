"""A rules-only baseline: keyword and pattern matching on the diff, no model call.

It answers one question for the benchmark: how much of the LLM's score could plain rules
get? The rules follow docs/personal-data-policy.md in its simplest reading, the way a regex
or Semgrep check would. They were written against the dev split only.
"""

import re
from collections.abc import Iterator

from reviewer.diff import ParsedDiff, parse_diff
from reviewer.schemas import Category, Finding, Side

CONFIDENCE = 0.6  # one fixed value: rules have no graded confidence
GAP = 6  # flagged lines this close in one file are one finding (one per risk)
WINDOW = 3  # a field definition or log call may span this many lines either way

# Direct identifiers and common personal fields, as names appear in code.
_PII = re.compile(
    r"e[-_]?mail|phone|mobile|msisdn|first_?name|last_?name|full_?name|surname"
    r"|date_?of_?birth|\bdob\b|birth_?date|birthday|\biban\b|passport|national_?id"
    r"|\bssn\b|tax_?id|street|postal_?code|zip_?code|\baddress(es)?\b|ip_?address|remote_addr"
    # special categories (Art. 9): health, beliefs, origin, biometrics
    r"|diagnos|medical|health|religio|ethnic|biometric|genetic|sexual",
    re.IGNORECASE,
)
# Whole request bodies or user objects in a log are personal data in the usual case.
_WHOLE = re.compile(r"req(uest)?\.(body|data|POST|json)|\bpayload\b", re.IGNORECASE)
# A protected value is not flagged when the protection is on or next to its line.
_PROTECTED = re.compile(r"encrypt|hash|mask|redact|anonymi[sz]|pseudonym", re.IGNORECASE)
_LOG = re.compile(
    r"\b(logger|log|logging|console|LOG|LOGGER)\.(debug|info|warn|warning|error|exception"
    r"|critical|log|trace|fatal)\b|\bprint\(|System\.(out|err)\.print|sentry|capture_?(message"
    r"|exception)|captureException|analytics\.|\.track\(|posthog",
    re.IGNORECASE,
)
_SCHEMA_PATH = re.compile(
    r"(^|/)(models?\.py|models/|migrations?/|schema\.prisma|entity/|entities/|domain/)"
    r"|\.sql$|Entity\.java$|changelog.*\.xml$",
    re.IGNORECASE,
)
_HTTP = re.compile(
    r"requests\.(post|put|patch|get)\(|httpx\.|\bfetch\(|axios\.|RestTemplate|restTemplate\."
    r"|WebClient|HttpClient|RestClient|\.postForEntity|\.exchange\(|\b\w*(http|client)\.(post|put|patch)\("
    r"|sendgrid|mailchimp|twilio|stripe\."
    r"|segment|hubspot|salesforce",
    re.IGNORECASE,
)
_ERASE = re.compile(r"anonymi[sz]|delete|erase|purge|scrub|forget|destroy", re.IGNORECASE)
_SOFT_DELETE = re.compile(
    r"set_?deleted|is_?deleted\s*=|deleted_?at\s*=|soft_?delete|setDeleted|deactivate",
    re.IGNORECASE,
)
_TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec)/|_test\.|\.test\.|\.spec\.|Test\.java$")
_SKIP_LINE = re.compile(r"^\s*(#|//|\*|/\*|import\b|from\b.+\bimport\b|package\b)")

_ARTICLES = {
    Category.PII_LOGGING: "Art. 5(1)(c)",
    Category.PII_STORAGE: "Art. 32",
    Category.THIRD_PARTY_TRANSFER: "Art. 28",
    Category.ERASURE_REGRESSION: "Art. 17",
}
_WHY = {
    Category.PII_LOGGING: "An added log or analytics call names a personal-data field.",
    Category.PII_STORAGE: "An added schema line names a personal-data field with no "
    "encryption on that line.",
    Category.THIRD_PARTY_TRANSFER: "An added outgoing HTTP or SDK call sits next to "
    "personal-data fields.",
    Category.ERASURE_REGRESSION: "Deletion or anonymisation code was removed and does not "
    "reappear elsewhere in the diff.",
}


def rules_review(diff: str) -> list[Finding]:
    parsed = parse_diff(diff)
    added_text = {
        _norm(parsed.line_text(f, Side.NEW, n) or "")
        for f in parsed.files
        for n in parsed.changed_lines(f, Side.NEW)
    }
    findings: list[Finding] = []
    for file in sorted(parsed.files):
        if _TEST_PATH.search(file):
            continue
        added = list(_lines(parsed, file, Side.NEW))
        removed = list(_lines(parsed, file, Side.OLD))
        hits: dict[Category, list[int]] = {category: [] for category in Category}
        by_line = dict(added)

        def near(n: int, after_only: bool = False, by_line: dict[int, str] = by_line) -> str:
            first = n if after_only else n - WINDOW
            return " ".join(by_line.get(i, "") for i in range(first, n + WINDOW + 1))

        for n, text in added:
            if _LOG.search(text):
                call = near(n, after_only=True)  # the call's own arguments, on later lines
                if (_PII.search(call) or _WHOLE.search(call)) and not _PROTECTED.search(call):
                    hits[Category.PII_LOGGING].append(n)
            elif _PII.search(text) and not _PROTECTED.search(near(n)) and _is_schema(file, text):
                hits[Category.PII_STORAGE].append(n)
        pii_lines = [n for n, text in added if _PII.search(text)]
        for n, text in added:
            if _HTTP.search(text) and any(abs(n - p) <= 12 for p in pii_lines):
                hits[Category.THIRD_PARTY_TRANSFER].append(n)
        erased = [n for n, text in removed if _ERASE.search(text) and _norm(text) not in added_text]
        # A hard delete replaced by a flag keeps the row: report the flag, on the new side.
        soft = [n for n, text in added if _SOFT_DELETE.search(text)] if erased else []
        hits[Category.ERASURE_REGRESSION] = soft or erased
        for category, lines in hits.items():
            side = Side.OLD if category is Category.ERASURE_REGRESSION and not soft else Side.NEW
            findings += [_finding(file, line, side, category) for line in _first_of_runs(lines)]
    return findings


def _lines(parsed: ParsedDiff, file: str, side: Side) -> Iterator[tuple[int, str]]:
    for n in sorted(parsed.changed_lines(file, side)):
        text = parsed.line_text(file, side, n) or ""
        if text.strip() and not _SKIP_LINE.match(text):
            yield n, text


_FIELD = re.compile(r"@Column|\bprivate\s+[\w<>]+\s+\w+\s*;|ADD COLUMN|add_column|addColumn")


def _is_schema(file: str, text: str) -> bool:
    """A schema file (models, migrations, Prisma, SQL), or a field declaration anywhere."""
    return bool(_SCHEMA_PATH.search(file) or _FIELD.search(text))


def _norm(text: str) -> str:
    return " ".join(text.split())


def _first_of_runs(lines: list[int]) -> list[int]:
    """The first line of each run of flagged lines; a run ends at a gap over GAP lines."""
    firsts: list[int] = []
    last: int | None = None
    for n in sorted(set(lines)):
        if last is None or n - last > GAP:
            firsts.append(n)
        last = n
    return firsts


def _finding(file: str, line: int, side: Side, category: Category) -> Finding:
    return Finding(
        file=file,
        line=line,
        side=side,
        category=category,
        confidence=CONFIDENCE,
        article=_ARTICLES[category],
        explanation=_WHY[category],
        suggested_fix="Check this line by hand: the rules baseline cannot tell context.",
    )
