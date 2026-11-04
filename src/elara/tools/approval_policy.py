"""
ELARA Deterministic Approval Policy.

This module enforces a STRICT, DETERMINISTIC approval policy that the LLM/Hermes
reasoning can NEVER override. All approval decisions are made by matching against
a fixed, immutable allow-list of explicit approval tokens.

AMBIGUOUS, CONDITIONAL, or UNCERTAIN responses are ALWAYS REJECTED.
No inference from tone, context, intent, or conversation history is performed.

DESIGN PRINCIPLES:
  1. Token-based matching only — no semantic interpretation
  2. Explicit allow-list — anything not matching is rejected
  3. Fail closed — uncertainty = rejection
  4. Deterministic — same input always produces same output
  5. No inference from context, tone, or history
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


# ============================================================
# Explicit approval tokens — ONLY these are accepted.
# Case-insensitive, whitespace-normalized matching.
# ============================================================
EXPLICIT_APPROVAL_TOKENS = frozenset({
    "YES",
    "APPROVE",
    "CONFIRM",
    "CONFIRMED",
    "GO",
})

# Tokens that are explicitly NOT approval (ambiguous/positive-but-not-committed)
AMBIGUOUS_REJECT_TOKENS = frozenset({
    "OK",
    "OKAY",
    "SURE",
    "FINE",
    "GO AHEAD",
    "DO IT",
    "YES PLEASE",
    "YEAH",
    "YEP",
    "YUP",
    "SOUNDS GOOD",
    "LOOKS GOOD",
    "MAYBE",
    "I GUESS",
    "COOL",
    "NO PROBLEM",
    "NOPROBLEM",
    "ALL GOOD",
    "ALLEGOOD",
    "SURE THING",
    "SURELY",
})

# Conditional / uncertain markers — if any present in the response,
# the response is rejected even if it contains a valid token.
CONDITIONAL_MARKERS = frozenset({
    "BUT",
    "WAIT",
    "HOWEVER",
    "UNLESS",
    "IF",
    "MIGHT",
    "COULD",
    "PROBABLY",
    "PERHAPS",
    "NOT SURE",
    "HESITANT",
})

# Simple ambiguous/positive words that on their own are rejected.
SIMPLE_AMBIGUOUS = frozenset({
    "OK",
    "OKAY",
    "SURE",
    "FINE",
    "YEAH",
    "YEP",
    "YUP",
    "MAYBE",
    "COOL",
    "GREAT",
    "NICE",
    "GOOD",
    "WOW",
    "AWESOME",
    "PERFECT",
    "LOVELY",
    "BRILLIANT",
})


@dataclass(frozen=True)
class ApprovalTokenResult:
    """Result of extracting an approval token from a response."""
    token: Optional[str] = None
    is_explicit_approval: bool = False
    is_ambiguous_and_rejected: bool = False
    contains_conditional_marker: bool = False
    contains_uncertain_marker: bool = False
    normalized_text: str = ""


def normalize_response(text: str) -> str:
    """
    Normalize a user response for token matching:
    - Strip leading/trailing whitespace
    - Collapse internal whitespace to single spaces
    - Convert to uppercase for case-insensitive matching
    """
    if not text:
        return ""
    return re.sub(r'\s+', ' ', text.strip()).upper()


def contains_conditional_or_uncertain(text: str) -> tuple[bool, bool]:
    """
    Check if a response contains conditional or uncertain markers.

    Returns (has_conditional, has_uncertain).
    Strips punctuation for word matching.
    """
    import string

    normalized = normalize_response(text)
    # Split into words and strip punctuation from each word
    raw_words = normalized.split()
    words = set()
    for w in raw_words:
        # Strip trailing/leading punctuation
        cleaned = w.strip(string.punctuation)
        if cleaned:
            words.add(cleaned)

    has_conditional = bool(words & CONDITIONAL_MARKERS)

    has_uncertain = bool(words & frozenset({
        "MAYBE", "MIGHT", "COULD", "PROBABLY", "PERHAPS",
        "NOT SURE", "HESITANT", "I GUESS", "I THINK",
        "THO", "THOUGH",
    }))

    return has_conditional, has_uncertain


def extract_approval_token(response: str) -> ApprovalTokenResult:
    """
    Extract and classify the approval token from a user response.

    This is the CORE enforcement function. It must NEVER be bypassed or
    overridden by semantic interpretation.

    Returns an ApprovalTokenResult with:
      - token: the extracted token (if any)
      - is_explicit_approval: True ONLY if the response matches an explicit token
      - is_ambiguous_and_rejected: True if the response matches an ambiguous token
      - contains_conditional_marker: True if response has conditional language
      - contains_uncertain_marker: True if response has uncertain language
      - normalized_text: the normalized version of the response
    """
    if not response or not response.strip():
        return ApprovalTokenResult(
            normalized_text="",
            is_ambiguous_and_rejected=True,
        )

    normalized = normalize_response(response)
    words = normalized.split()

    # Check for conditional/uncertain markers FIRST — these veto everything.
    has_conditional, has_uncertain = contains_conditional_or_uncertain(response)

    if has_conditional:
        # Response contains "but", "wait", "however", "if", etc.
        # EVEN IF it contains "YES", it is rejected.
        return ApprovalTokenResult(
            normalized_text=normalized,
            token=words[0] if words else None,
            is_explicit_approval=False,
            contains_conditional_marker=True,
        )

    if has_uncertain:
        # Response contains "maybe", "I guess", "not sure", etc.
        return ApprovalTokenResult(
            normalized_text=normalized,
            token=words[0] if words else None,
            is_explicit_approval=False,
            contains_uncertain_marker=True,
        )

    # Check if the ENTIRE response (after normalization) is exactly one of
    # the explicit approval tokens. This handles "YES", "APPROVE", "GO", etc.
    if normalized in EXPLICIT_APPROVAL_TOKENS:
        return ApprovalTokenResult(
            normalized_text=normalized,
            token=normalized,
            is_explicit_approval=True,
        )

    # Check if response is exactly one of the ambiguous reject tokens.
    if normalized in AMBIGUOUS_REJECT_TOKENS:
        return ApprovalTokenResult(
            normalized_text=normalized,
            token=normalized,
            is_ambiguous_and_rejected=True,
        )

    # Check for multi-word explicit tokens (e.g., "GO AHEAD" should be rejected,
    # but "YES PLEASE" is also rejected).
    # Also check if response STARTS WITH an explicit token followed by other words
    # that indicate ambiguity.

    # Check simple ambiguous words (single-word responses)
    if normalized in SIMPLE_AMBIGUOUS:
        return ApprovalTokenResult(
            normalized_text=normalized,
            token=normalized,
            is_ambiguous_and_rejected=True,
        )

    # Response is something else — not matching any known token.
    # This could be a sentence like "I authorize this" — REJECT.
    # Only exact token matches are accepted.
    return ApprovalTokenResult(
        normalized_text=normalized,
        token=words[0] if words else None,
        is_explicit_approval=False,
        is_ambiguous_and_rejected=True,
    )


def is_approval_granted(response: str) -> bool:
    """
    Convenience function: does this response grant approval?

    Returns True ONLY if the response matches an explicit approval token
    AND contains no conditional or uncertain markers.

    This is the function that should be called by the approval enforcement layer.
    """
    result = extract_approval_token(response)
    return result.is_explicit_approval and not result.contains_conditional_marker


class ApprovalPolicy:
    """
    Deterministic approval policy engine.

    This class is the authoritative enforcement point for all approval decisions.
    It must be called by the execution layer before any action is taken.

    The LLM/Hermes must NEVER override the result of this policy.
    """

    def __init__(self, expiry_delta_seconds: int = 300):
        """
        Initialize the approval policy.

        Args:
            expiry_delta_seconds: How long an approval request is valid (default 300s = 5 min).
        """
        self.expiry_delta_seconds = expiry_delta_seconds

    def evaluate(self, response: str) -> ApprovalTokenResult:
        """
        Evaluate a user response against the approval policy.

        This is the PRIMARY entry point. Call this to determine if a response
        constitutes valid approval.

        Args:
            response: The raw user response text.

        Returns:
            ApprovalTokenResult with full classification.
        """
        return extract_approval_token(response)

    def is_approved(self, response: str) -> bool:
        """
        Is this response an approved authorization?

        Returns True ONLY for explicit approval tokens with no conditional markers.
        """
        result = self.evaluate(response)
        return result.is_explicit_approval and not result.contains_conditional_marker

    def is_rejected(self, response: str) -> bool:
        """
        Is this response explicitly rejected by policy?

        Returns True for ambiguous tokens, conditional responses, empty responses,
        or anything that does not match an explicit approval token.
        """
        result = self.evaluate(response)
        return (not result.is_explicit_approval) or result.contains_conditional_marker

    def get_rejection_reason(self, response: str) -> str:
        """
        Get a human-readable rejection reason for a response.

        Used for audit logging and user feedback.
        """
        result = self.evaluate(response)

        if not response or not response.strip():
            return "Empty response — no approval granted"

        if result.contains_conditional_marker:
            return f"Response contains conditional language: '{result.normalized_text}'. Conditional responses are not accepted."

        if result.contains_uncertain_marker:
            return f"Response contains uncertain language: '{result.normalized_text}'. Uncertain responses are not accepted."

        if result.is_ambiguous_and_rejected:
            return f"'{result.normalized_text}' is not an explicit approval token. Must be YES, APPROVE, CONFIRM, CONFIRMED, or GO."

        if result.normalized_text not in EXPLICIT_APPROVAL_TOKENS:
            return f"'{result.normalized_text}' is not a recognized approval token. Must be YES, APPROVE, CONFIRM, CONFIRMED, or GO."

        return "Unknown rejection reason"
