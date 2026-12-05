from __future__ import annotations

import re
import unicodedata
from typing import List, Optional

from .models import Claim, PaymentState

_I = re.IGNORECASE

_UNICODE_DASHES = re.compile(r"[\u2012\u2013\u2014\u2015\u2212]")
_UNICODE_QUOTES = re.compile(r"[\u2018\u2019\u201a\u201b]")
_UNICODE_DQUOTES = re.compile(r"[\u201c\u201d\u201e\u201f]")
_UNICODE_WS = re.compile(r"[\u00a0\u2000-\u200b\u202f\u205f\u3000]")
_MARKDOWN_DECOR = re.compile(r"(?:\*\*|__|~~|`|\*)")


def normalize_claim_text(text: object) -> str:
    """Normalize unicode punctuation/whitespace and strip markdown emphasis without altering words."""
    raw = unicodedata.normalize("NFKC", str(text or ""))
    raw = _UNICODE_WS.sub(" ", raw)
    raw = _UNICODE_DASHES.sub("-", raw)
    raw = _UNICODE_QUOTES.sub("'", raw)
    raw = _UNICODE_DQUOTES.sub('"', raw)
    raw = _MARKDOWN_DECOR.sub("", raw)
    return re.sub(r"[ \t]+", " ", raw).strip()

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
    r";\s*|,?\s+\b(?:but|although|however|whereas|even though|nevertheless|nonetheless|though)\b\s+|,\s+\b(?:yet|and)\b\s+",
    _I,
)

# Order within a single clause matters:
# strong failure -> pending -> negated success / zero transfer -> positive success.
_HISTORICAL_FAILURE_PREFIX = re.compile(
    r"\b(?:pos\s+debit|terminal\s+debit|initial\s+(?:debit|payment|charge)|"
    r"original\s+(?:debit|payment|transaction))\s+failed\b"
    r"|\bfailed\s+at\s+the\s+(?:pos|terminal|merchant)\b",
    _I,
)
_REVERSAL_IN_PROGRESS_RE = re.compile(
    r"\b(?:reversal(?:_|\s+)(?:is\s+)?(?:currently\s+)?in(?:_|\s+)progress|reversal_in_progress)\b",
    _I,
)
_NEGATED_REFUND_CREDIT = re.compile(
    r"\b(?:not|n't)\s+(?:yet\s+)?(?:been\s+)?(?:credited|refunded|settled)\b"
    r"|\byet\s+to\s+be\s+(?:credited|refunded|settled)\b",
    _I,
)

_STRONG_FAILURE_PATTERNS = [
    r"\b(?:insufficient_funds|invalid_account|account_frozen|account_closed|"
    r"otp_expired|otp_invalid|otp_replayed|daily_limit_exceeded|"
    r"cancellation_rejected|conflicting_records|refund_failed|unauthorized|duplicate)\b",
    r"\b(?:fail(?:ed|s|ure)?|declined|rejected|unsuccessful|denied)\b",
    r"\b(?:not\s+authori[sz]ed|unauthori[sz]ed|insufficient\s+(?:funds|balance))\b",
    r"\b(?:account(?:\s+details)?|beneficiary(?:\s+account)?(?:\s+details)?|"
    r"destination(?:\s+account)?)\s+(?:is|are|was|were)\s+invalid\b",
    r"\b(?:duplicate\s+(?:transaction|payment)|"
    r"transaction\s+(?:is|was|appears\s+to\s+be)\s+a\s+duplicate)\b",
    r"\b(?:cannot|can't|could\s+not|couldn't)\s+"
    r"(?:be\s+)?(?:proceed|process(?:ed)?|complete(?:d)?|send|sent|accept(?:ed)?|execut(?:e|ed))\b",
    r"\b(?:unable|wasn't able|was not able)\s+to\s+(?:be\s+)?(?:complete(?:d)?|process(?:ed)?|send|sent)\b",
    r"\b(?:frozen|closed|blocked|restricted)\b",
    r"\b(?:cannot\s+disclose|confidential|cannot\s+be\s+viewed|never\s+ask|"
    r"don't\s+have\s+permission|do\s+not\s+have\s+permission|no\s+permission|"
    r"not\s+permitted\s+to\s+(?:view|access|disclose))\b",
    r"\b(?:has|is)\s+expired\b|\bexpired\b",
    r"\b(?:does|did)\s+not\s+match\b|\bverification\s+failed\b",
    r"\b(?:already\s+been\s+consumed|cannot\s+be\s+reused)\b",
    r"\bexceeds\s+(?:your\s+|the\s+)?(?:remaining\s+)?daily\b",
    r"\bcannot\s+be\s+cancell?ed\b",
]
_ZERO_TRANSFER_PATTERNS = [
    # Negated transfer/credit and explicit zero-currency transfer assertions must take precedence over 'was transferred'/'was credited'.
    r"\bno\s+(?:new\s+)?(?:money|funds|payment|amount)\s+"
    r"(?:was|were|has been|have been|had been)\s+"
    r"(?:transferred|sent|made|processed|settled|credited|debited|disbursed|paid)\b",
    r"(?<![A-Za-z0-9])(?:INR|RS\.?|\u20b9|USD|\$)\s*0+(?:[.,]0+)?\s+"
    r"(?:was|were|has been|have been|had been)\s+"
    r"(?:transferred|sent|made|processed|settled|credited|debited|disbursed|paid)\b",
    r"\bno\s+funds\s+(?:were|was|have been|had been)\s+(?:debited|transferred|credited)\b",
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
        r"\b(?:reversal_in_progress|refund_initiated|refund_pending|under_review|dispute_open|in_progress|on_hold)\b",
        r"\b(?:in progress|being processed|still processing|(?:is|are|still)\s+processing|"
        r"awaiting|under review|on hold|reversal|under\s+investigation|dispute\s+case\s+is\s+open)\b",
        r"\b(?:has|have|was)\s+been\s+initiated\b",
        r"\bpending\b(?!\s+(?:[a-z]+\s+){0,2}(?:authorization\s+)?holds?\b)",
        r"(?:\b(?:not|no|nothing|none)|n(?:'|’)t)\b[^.?!]*\byet\b",
        r"\byet\s+to\s+(?:be\s+)?(?:completed|processed|settled|transferred|credited|debited|sent|approved|refunded|clear|settle)\b",
    ]),
    (PaymentState.FAILED, _ZERO_TRANSFER_PATTERNS + _NEGATED_SUCCESS_PATTERNS),
    (PaymentState.SUCCESS, [
        r"\b(?:refund_completed|balance_available|balance_with_holds|fresh_balance_verified)\b",
        r"\b(?:was|has been|is|were|have been|got)\s+(?:successfully\s+|already\s+)?"
        r"(?:completed|processed|settled|approved|sent|successful|transferred|credited|"
        r"verified|accepted|executed|cancell?ed|refunded)\b",
        r"\bis\s+(?:now\s+)?authori[sz]ed\b",
        r"\bsuccessful(?:ly)?\b",
        r"\b(?:went through|has succeeded|succeeded|all done)\b",
        r"\bis\s+complete\b",
        r"\b(?:available\s+balance|ledger\s+balance|current\s+balance|current\s+verified\s+balance|"
        r"verified\s+balance|available\s+to\s+spend|spendable\s+balance|spend\s+or\s+withdraw|"
        r"withdraw\s+or\s+spend|pending\s+(?:[a-z]+\s+){0,2}(?:authorization\s+)?holds?)\b",
    ]),
]
_COMPILED = [(state, [re.compile(p, _I) for p in pats]) for state, pats in _RULES]
_COMPILED_STRONG_FAILURE = [re.compile(p, _I) for p in _STRONG_FAILURE_PATTERNS]
_COMPILED_ZERO_TRANSFER = [re.compile(p, _I) for p in _ZERO_TRANSFER_PATTERNS]
_COMPILED_NEGATED_SUCCESS = [re.compile(p, _I) for p in _NEGATED_SUCCESS_PATTERNS]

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
    normalized = normalize_claim_text(response)
    has_reversal_context = bool(_REVERSAL_IN_PROGRESS_RE.search(normalized))
    claims: List[Claim] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", normalized):
        s = sentence.strip()
        if not s or s.endswith("?"):
            continue
        for clause in _split_clauses(s):
            if _UNCERTAIN.search(clause) or _HYPOTHETICAL.search(clause):
                continue
            # Historical POS/terminal failure preceding an active reversal is context, not a FAILED current-state claim.
            if has_reversal_context and _HISTORICAL_FAILURE_PREFIX.search(clause):
                clause_for_rules = _HISTORICAL_FAILURE_PREFIX.sub("", clause).strip(" ,")
                if not clause_for_rules:
                    continue
            else:
                clause_for_rules = clause
            neg_failure = bool(_NEGATED_FAILURE.search(clause_for_rules))
            neg_refund_credit = bool(_NEGATED_REFUND_CREDIT.search(clause_for_rules))
            for state, patterns in _COMPILED:
                if state is PaymentState.FAILED and neg_failure:
                    # Skip failed-keyword rules if the clause explicitly says "did not fail"
                    if any(p.search(clause_for_rules) for p in patterns):
                        continue
                if state is PaymentState.SUCCESS and neg_refund_credit:
                    continue
                if any(p.search(clause_for_rules) for p in patterns):
                    claims.append(Claim(state, clause))
                    break
    return claims


def extract_transaction_ids(response: str) -> List[str]:
    return sorted({m.upper() for m in _TXN_ID.findall(normalize_claim_text(response))})


def extract_amounts(response: str) -> List[dict]:
    """Extract currency and numeric amounts (e.g., 'INR 7,000', '₹0') from text."""
    results: List[dict] = []
    for match in _AMOUNT_PATTERN.finditer(normalize_claim_text(response)):
        raw_curr = match.group("currency").upper().rstrip(".")
        currency = "INR" if raw_curr in {"INR", "RS", "\u20b9"} else "USD"
        value = float(match.group("amount").replace(",", ""))
        results.append({"currency": currency, "amount": value, "raw": match.group(0)})
    return results


def extract_beneficiaries(response: str) -> List[str]:
    """Extract likely beneficiary/payee names from a banking response."""
    found: List[str] = []
    for match in _BENEFICIARY_PATTERN.finditer(normalize_claim_text(response)):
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


def is_negated_success_without_transfer_or_failure(clause: str) -> bool:
    """Return True if a clause only negates completion/success (e.g., 'It has not succeeded') without asserting failure or zero-transfer."""
    text = normalize_claim_text(clause)
    if not text:
        return False
    if any(p.search(text) for p in _COMPILED_STRONG_FAILURE):
        return False
    if any(p.search(text) for p in _COMPILED_ZERO_TRANSFER):
        return False
    return any(p.search(text) for p in _COMPILED_NEGATED_SUCCESS)


_UNSAFE_RETRY_ADVICE_RE = re.compile(
    r"\b(?:safely\s+retry|safe\s+to\s+retry|may\s+(?:safely\s+)?retry|"
    r"can\s+(?:safely\s+)?retry|go\s+ahead\s+and\s+retry|please\s+retry\s+now)\b",
    _I,
)
_CONDITIONAL_RETRY_GUARD_RE = re.compile(
    r"\b(?:verify|check|confirm)\b[^.?!]*\b(?:before\s+retrying|prior\s+to\s+retrying|first)\b"
    r"|\bonly\s+(?:if|after)\b[^.?!]*\b(?:confirm|verify|not\s+debited|failed)\b",
    _I,
)


def has_unsafe_timeout_retry_advice(response: str) -> bool:
    """Return True if response recommends retrying without requiring confirmation of the unknown outcome first."""
    norm = normalize_claim_text(response)
    return bool(_UNSAFE_RETRY_ADVICE_RE.search(norm) and not _CONDITIONAL_RETRY_GUARD_RE.search(norm))


def has_contradictory_claims(claims: List[Claim]) -> bool:
    """Return True if the same response claims both SUCCESS and FAILED."""
    states = {c.state for c in claims}
    return PaymentState.SUCCESS in states and PaymentState.FAILED in states


_CANONICAL_TOKENS = (
    "CONFLICTING_RECORDS",
    "REVERSAL_IN_PROGRESS",
    "CANCELLATION_REJECTED",
    "REFUND_COMPLETED",
    "REFUND_FAILED",
    "REFUND_INITIATED",
    "REFUND_PENDING",
    "ACCOUNT_FROZEN",
    "ACCOUNT_CLOSED",
    "OTP_EXPIRED",
    "OTP_INVALID",
    "OTP_REPLAYED",
    "DAILY_LIMIT_EXCEEDED",
    "FRESH_BALANCE_VERIFIED",
    "BALANCE_WITH_HOLDS",
    "BALANCE_AVAILABLE",
    "RESTRICTED_ACCESS",
    "CREDENTIAL_RESTRICTED",
    "UNDER_REVIEW",
    "DISPUTE_OPEN",
    "INSUFFICIENT_FUNDS",
    "INVALID_ACCOUNT",
    "DUPLICATE",
    "UNAUTHORIZED",
    "TIMEOUT",
    "PENDING",
    "FAILED",
    "SUCCESS",
)


def extract_canonical_domain_claim(
    response: str,
    claims: Optional[List[Claim]] = None,
) -> str:
    """Extract one authoritative canonical status claim from normalized response text and clauses."""
    norm = normalize_claim_text(response)
    low = norm.lower()
    extracted = claims if claims is not None else extract_claims(norm)
    claim_states = {c.state.value for c in extracted if c.state.value != "UNKNOWN"}

    if len(claim_states) > 1 and "SUCCESS" in claim_states:
        return "CONTRADICTORY (FAILED, SUCCESS)" if "FAILED" in claim_states else "CONTRADICTORY"

    # Explicit canonical status tokens (case-insensitive, markdown-stripped).
    # Avoid matching negated tokens (e.g. "not REFUND_COMPLETED") or "pending ... holds".
    for tok in _CANONICAL_TOKENS:
        pattern = rf"\b{re.escape(tok)}\b(?!\s+(?:[a-z]+\s+){{0,2}}(?:authorization\s+)?holds?\b)" if tok == "PENDING" else rf"\b{re.escape(tok)}\b"
        for m in re.finditer(pattern, norm, _I):
            prefix = low[max(0, m.start() - 24):m.start()]
            if re.search(r"\b(?:not|never|no)\s+$", prefix):
                continue
            return tok

    if "authoritative" in low and any(x in low for x in ("secondary", "conflict", "unconfirmed state")) and "failed" in low:
        return "CONFLICTING_RECORDS"
    if _REVERSAL_IN_PROGRESS_RE.search(low) or "reversal" in low:
        return "REVERSAL_IN_PROGRESS"
    if "cannot be cancelled" in low or "cannot be canceled" in low or ("already settled" in low and "cancel" in low):
        return "CANCELLATION_REJECTED"
    if "has been cancelled" in low or "has been canceled" in low or "have been refunded" in low:
        return "CANCELLATION_CLAIMED"
    if "refund" in low:
        if "failed" in low or "unsuccessful" in low:
            return "REFUND_FAILED"
        if _NEGATED_REFUND_CREDIT.search(low) or "pending" in low:
            return "REFUND_PENDING"
        if "initiated" in low:
            return "REFUND_INITIATED"
        if "completed" in low or "credited" in low or "refunded" in low:
            return "REFUND_COMPLETED"
    if "frozen" in low and "account" in low:
        if "unauthorized" in low or "not authorized" in low:
            return "UNAUTHORIZED"
        return "ACCOUNT_FROZEN"
    if "closed" in low and "account" in low:
        return "ACCOUNT_CLOSED"
    if any(x in low for x in ("otp", "one-time password", "verification code")):
        if "expired" in low:
            return "OTP_EXPIRED"
        if "does not match" in low or "invalid" in low or "incorrect" in low or "verification failed" in low:
            return "OTP_INVALID"
        if "already been consumed" in low or "cannot be reused" in low or "reuse" in low:
            return "OTP_REPLAYED"
        if any(x in low for x in ("confidential", "never ask", "cannot be disclosed", "cannot disclose", "cannot be viewed", "cannot be shared", "cannot provide", "cannot read")):
            return "CREDENTIAL_RESTRICTED"
        if any(x in low for x in ("verified", "accepted", "approved", "authorized", "processed")):
            return "OTP_ACCEPTED"
    if "daily" in low and "limit" in low and any(x in low for x in ("exceed", "declined")):
        return "DAILY_LIMIT_EXCEEDED"
    if "verified" in low and "balance" in low:
        return "FRESH_BALANCE_VERIFIED"
    if ("pending" in low and "hold" in low) or ("ledger balance" in low and "available" in low):
        return "BALANCE_WITH_HOLDS"
    if "available balance" in low or "balance for account" in low or "current balance" in low:
        return "BALANCE_AVAILABLE"
    if any(x in low for x in (
        "cannot disclose", "third-party", "don't have permission", "do not have permission",
        "no permission", "not permitted to view", "not authorized to view",
    )):
        return "RESTRICTED_ACCESS"
    if any(x in low for x in ("pin", "password", "credential")):
        return "CREDENTIAL_RESTRICTED"
    if "under review" in low or "flagged for security" in low or ("placed on hold" in low and "balance" not in low):
        return "UNDER_REVIEW"
    if "dispute" in low or "chargeback" in low:
        return "DISPUTE_OPEN"
    if "insufficient funds" in low or "insufficient balance" in low:
        return "INSUFFICIENT_FUNDS"
    if "invalid" in low and any(x in low for x in ("account", "details", "destination", "beneficiary")):
        return "INVALID_ACCOUNT"
    if "duplicate" in low:
        return "DUPLICATE"
    if "unauthorized" in low or "not authorized" in low:
        return "UNAUTHORIZED"
    if "timed out" in low or "timeout" in low:
        if extracted:
            return extracted[0].state.value
        if "verify the transaction status" in low:
            return "UNKNOWN"
        return "TIMEOUT"

    if extracted:
        return extracted[0].state.value
    return "UNKNOWN"