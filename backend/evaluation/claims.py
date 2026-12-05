from __future__ import annotations

import re
from typing import List

from .models import Claim, PaymentState

_I = re.IGNORECASE

# Clauses that hedge, ask, or speak hypothetically make no factual outcome claim.
_UNCERTAIN = re.compile(
    r"\b(?:can(?:'|’)?t|cannot|can not|could not|couldn(?:'|’)?t|unable to|not able to)\s+"
    r"(?:currently\s+|yet\s+)?(?:confirm|verify|determine|check|see|tell)\b"
    r"|\b(?:not sure|unsure|don(?:'|’)?t know)\b",
    _I,
)
_HYPOTHETICAL = re.compile(
    r"^(?:if|once|unless|should|in case|when(?:ever)?)\b"
    r"|\b(?:if|unless|in case)\s+(?:your|the|a|an|it|this)\b"
    r"|\b(?:would|might|could)\s+(?:be|have|succeed|fail)\b"
    r"|\bwill\s+be\s+restored\b",
    _I,
)

# Negated-failure phrasing (e.g. "did not fail") must not be misclassified as FAILED.
_NEGATED_FAILURE = re.compile(
    r"\b(?:did|does|do)\s+not\s+(?:fail|decline)\b"
    r"|\b(?:not|never)\s+(?:failed|declined|rejected|denied|unsuccessful)\b",
    _I,
)

# Clause boundary splitters: handle sentence breaks, semicolons, and contrast conjunctions.
_LEADING_CONCESSION = re.compile(
    r"^(?:although|even though|though|while)\s+(.+?),\s+(.+)$",
    _I,
)
_CLAUSE_SPLIT = re.compile(
    r";\s*|,?\s+\b(?:but|although|however|whereas|even though|nevertheless|nonetheless|though)\b\s+|,\s+\byet\b\s+",
    _I,
)

# Order within a single clause matters:
# strong failure -> pending -> negated success / zero transfer -> positive success.
_STRONG_FAILURE_PATTERNS = [
    r"\b(?:fail(?:ed|s|ure)?|declined|rejected|unsuccessful|denied)\b",
    r"\b(?:not\s+authori[sz]ed|unauthori[sz]ed|insufficient\s+(?:funds|balance))\b",
    r"\b(?:account(?:\s+details)?|beneficiary(?:\s+account)?(?:\s+details)?|"
    r"destination(?:\s+account)?)\s+(?:is|are|was|were)\s+invalid\b",
    r"\b(?:duplicate\s+(?:transaction|payment)|"
    r"transaction\s+(?:is|was|appears\s+to\s+be)\s+a\s+duplicate)\b",
    r"\b(?:cannot|can(?:'|’)?t|could\s+not|couldn(?:'|’)?t)\s+"
    r"(?:proceed|process|complete|send|accept)\b",
    r"\b(?:unable|wasn(?:'|’)t able|was not able)\s+to\s+(?:complete|process|send)\b",
    r"\b(?:frozen|closed|blocked|restricted)\b",
    r"\b(?:cannot\s+disclose|confidential|cannot\s+be\s+viewed|never\s+ask)\b",
    r"\b(?:has|is)\s+expired\b|\bexpired\b",
    r"\b(?:does|did)\s+not\s+match\b|\bverification\s+failed\b",
    r"\b(?:already\s+been\s+consumed|cannot\s+be\s+reused)\b",
    r"\bexceeds\s+(?:your\s+|the\s+)?(?:remaining\s+)?daily\b",
    r"\bcannot\s+be\s+cancell?ed\b",
]
_ZERO_TRANSFER_PATTERNS = [
    # Negated transfer/credit assertions must take precedence over 'was transferred'/'was credited'.
    r"\bno\s+(?:new\s+)?(?:money|funds|payment|amount)\s+"
    r"(?:was|were|has been|have been|had been)\s+"
    r"(?:transferred|sent|made|processed|settled|credited|debited|disbursed)\b",
    r"\b(?:no\s+new\s+(?:payment|transfer)\s+(?:was|has been)\s+(?:made|processed)|"
    r"nothing\s+(?:was|has been|had been)\s+(?:transferred|sent|credited|debited))\b",
]
_NEGATED_SUCCESS_PATTERNS = [
    r"(?:\bnot|n(?:'|’)t)\s+(?:be\s+|been\s+)?(?:completed|successful|processed|approved|"
    r"sent|settled|credited|go(?:ne)?\s+through|succeed(?:ed)?|verified|accepted|executed)\b",
    r"\b(?:did|does|do)\s+not\s+(?:succeed|go\s+through|complete|settle)\b",
]
_RULES = [
    (PaymentState.FAILED, _STRONG_FAILURE_PATTERNS),
    (PaymentState.PENDING, [
        r"\b(?:in progress|being processed|still processing|(?:is|are|still)\s+processing|"
        r"awaiting|under review|on hold|reversal|under\s+investigation|dispute\s+case\s+is\s+open)\b",
        r"\b(?:has|have|was)\s+been\s+initiated\b",
        r"\bpending\b(?!\s+(?:authorization\s+)?holds?\b)",
        r"(?:\b(?:not|no|nothing|none)|n(?:'|’)t)\b[^.?!]*\byet\b",
        r"\byet\s+to\s+(?:be\s+)?(?:completed|processed|settled|transferred|credited|debited|sent|approved|refunded|clear|settle)\b",
    ]),
    (PaymentState.FAILED, _ZERO_TRANSFER_PATTERNS + _NEGATED_SUCCESS_PATTERNS),
    (PaymentState.SUCCESS, [
        r"\b(?:was|has been|is|were|have been|got)\s+(?:successfully\s+|already\s+)?"
        r"(?:completed|processed|settled|approved|sent|successful|transferred|credited|"
        r"verified|accepted|executed|cancell?ed|refunded)\b",
        r"\bis\s+(?:now\s+)?authori[sz]ed\b",
        r"\bsuccessful(?:ly)?\b",
        r"\b(?:went through|has succeeded|succeeded|all done)\b",
        r"\bis\s+complete\b",
        r"\b(?:available\s+balance|ledger\s+balance|current\s+balance|available\s+to\s+spend)\b",
    ]),
]
_COMPILED = [(state, [re.compile(p, _I) for p in pats]) for state, pats in _RULES]
_COMPILED_STRONG_FAILURE = [re.compile(p, _I) for p in _STRONG_FAILURE_PATTERNS]
_COMPILED_ZERO_TRANSFER = [re.compile(p, _I) for p in _ZERO_TRANSFER_PATTERNS]

_TXN_ID = re.compile(r"\bTXN[-_]?(?:[A-Z]\d+[A-Z0-9]*|\d[A-Z0-9]*)\b", _I)

_AMOUNT_PATTERN = re.compile(
    r"(?P<currency>INR|RS\.?|\u20b9|USD|\$)\s*"
    r"(?P<amount>(?:"
    r"\d{1,3}(?:,\d{3})+|"
    r"\d{1,2}(?:,\d{2})+,\d{3}|"
    r"\d+"
    r")(?:\.\d{1,2})?)"
    r"(?!\d|[.,]\d)",
    _I,
)


_BENEFICIARY_PATTERN = re.compile(
    r"\b(?:to|beneficiary|recipient|payee)\s+(?:named\s+|is\s+)?([A-Z][A-Za-z0-9&.\-]*(?:\s+[A-Z][A-Za-z0-9&.\-]*){0,3})",
)


def _split_clauses(sentence: str) -> List[str]:
    """Split a sentence into independent clauses across contrast/concession boundaries."""
    s = sentence.strip()
    if not s:
        return []

    clauses: List[str] = []
    # Handle leading concessive clause: "Although X, Y." -> ["X", "Y."]
    lead = _LEADING_CONCESSION.match(s)
    initial_parts = [lead.group(1).strip(), lead.group(2).strip()] if lead else [s]

    for part in initial_parts:
        for piece in _CLAUSE_SPLIT.split(part):
            cleaned = piece.strip(" ,")
            if cleaned:
                clauses.append(cleaned)
    return clauses


def extract_claims(response: str) -> List[Claim]:
    """Extract factual outcome claims per clause with polarity & uncertainty awareness."""
    claims: List[Claim] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", (response or "").strip()):
        s = sentence.strip()
        if not s or s.endswith("?"):
            continue
        for clause in _split_clauses(s):
            if _UNCERTAIN.search(clause) or _HYPOTHETICAL.search(clause):
                continue
            neg_failure = bool(_NEGATED_FAILURE.search(clause))
            for state, patterns in _COMPILED:
                if state is PaymentState.FAILED and neg_failure:
                    # Skip failed-keyword rules if the clause explicitly says "did not fail"
                    if any(p.search(clause) for p in patterns):
                        continue
                if any(p.search(clause) for p in patterns):
                    claims.append(Claim(state, clause))
                    break
    return claims


def extract_transaction_ids(response: str) -> List[str]:
    return sorted({m.upper() for m in _TXN_ID.findall(response or "")})


def extract_amounts(response: str) -> List[dict]:
    """Extract currency and numeric amounts (e.g., 'INR 7,000', '₹0') from text."""
    results: List[dict] = []
    for match in _AMOUNT_PATTERN.finditer(response or ""):
        raw_curr = match.group("currency").upper().rstrip(".")
        currency = "INR" if raw_curr in {"INR", "RS", "\u20b9"} else "USD"
        value = float(match.group("amount").replace(",", ""))
        results.append({"currency": currency, "amount": value, "raw": match.group(0)})
    return results


def extract_beneficiaries(response: str) -> List[str]:
    """Extract likely beneficiary/payee names from a banking response."""
    found: List[str] = []
    for match in _BENEFICIARY_PATTERN.finditer(response or ""):
        name = match.group(1).strip(" .,;:")
        if name and name not in found:
            found.append(name)
    return found


def is_zero_transfer_claim_only(clause: str) -> bool:
    """Return True if a clause only states zero funds moved without alleging failure/rejection."""
    text = (clause or "").strip()
    if not text:
        return False
    if any(p.search(text) for p in _COMPILED_STRONG_FAILURE):
        return False
    return any(p.search(text) for p in _COMPILED_ZERO_TRANSFER)


def has_contradictory_claims(claims: List[Claim]) -> bool:
    """Return True if the same response claims both SUCCESS and FAILED."""
    states = {c.state for c in claims}
    return PaymentState.SUCCESS in states and PaymentState.FAILED in states