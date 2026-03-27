# infrastructure/validation.py
#
# Response validation, safety filtering, quality gates, and automated repair
# for the RAG pipeline.

import json
import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ValidationError

from api.schemas import IngestionRequest

# ---------------------------------------------------------------------------
# Embedding model (lazy-loaded)
# ---------------------------------------------------------------------------
_similarity_model = None


def _get_similarity_model():
    global _similarity_model
    if _similarity_model is None:
        from sentence_transformers import SentenceTransformer
        _similarity_model = SentenceTransformer("all-MiniLM-L6-v2")
    return _similarity_model


def _cosine_similarity(a, b) -> float:
    import numpy as np
    a, b = np.array(a), np.array(b)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-10))


# ---------------------------------------------------------------------------
# Schema validation
# ---------------------------------------------------------------------------

def validate_ingestion_schema(data: Dict[str, Any]) -> List[str]:
    errors = []
    try:
        IngestionRequest.parse_obj(data)
    except ValidationError as e:
        for error in e.errors():
            errors.append(
                f"Validation error at "
                f"{'.'.join(str(loc) for loc in error['loc'])}: {error['msg']}"
            )
    return errors


# ---------------------------------------------------------------------------
# Response validation
# ---------------------------------------------------------------------------

def detect_hallucinations(response: str, sources: List[str]) -> bool:
    """
    Detects likely hallucinations by checking whether each sentence in the
    response has a reasonable overlap with at least one source passage.

    Uses sentence-level semantic similarity.  Returns True if hallucinations
    are detected.
    """
    if not sources or not response.strip():
        return False

    model = _get_similarity_model()
    response_sentences = _split_sentences(response)

    if not response_sentences:
        return False

    source_embeddings = model.encode(sources)
    sentence_embeddings = model.encode(response_sentences)

    hallucination_count = 0
    for sent_emb in sentence_embeddings:
        max_sim = max(
            _cosine_similarity(sent_emb, src_emb) for src_emb in source_embeddings
        )
        if max_sim < 0.35:
            hallucination_count += 1

    # Flag if more than 30% of sentences look ungrounded
    return hallucination_count / len(response_sentences) > 0.3


def check_factual_consistency(response: str, knowledge_base: Any) -> bool:
    """
    Checks factual consistency by verifying that key claims in the response
    can be traced back to the knowledge base (list of source strings).
    """
    if not isinstance(knowledge_base, list) or not knowledge_base:
        return True

    model = _get_similarity_model()
    response_sentences = _split_sentences(response)
    if not response_sentences:
        return True

    kb_text = " ".join(knowledge_base)
    kb_emb = model.encode([kb_text])[0]
    resp_emb = model.encode([response])[0]

    return _cosine_similarity(resp_emb, kb_emb) >= 0.3


def check_logical_consistency(response: str) -> bool:
    """
    Checks for basic logical inconsistencies by looking for contradictory
    patterns within the response.
    """
    contradiction_pairs = [
        (r"\bis\b", r"\bis not\b"),
        (r"\balways\b", r"\bnever\b"),
        (r"\ball\b", r"\bnone\b"),
        (r"\bincreases?\b", r"\bdecreases?\b"),
        (r"\btrue\b", r"\bfalse\b"),
    ]

    sentences = _split_sentences(response)
    if len(sentences) < 2:
        return True

    for s1 in sentences:
        for s2 in sentences:
            if s1 == s2:
                continue
            # Check if two sentences share a subject but make contradictory claims
            overlap = SequenceMatcher(None, s1.lower(), s2.lower()).ratio()
            if overlap > 0.6:
                for pos_pat, neg_pat in contradiction_pairs:
                    if (re.search(pos_pat, s1, re.I) and re.search(neg_pat, s2, re.I)):
                        return False
    return True


def verify_source_grounding(response: str, sources: List[str]) -> bool:
    """
    Verifies that the response is grounded in the provided sources by checking
    semantic similarity of each response sentence against the source corpus.
    """
    if not sources:
        return True

    model = _get_similarity_model()
    sentences = _split_sentences(response)
    if not sentences:
        return True

    source_text = " ".join(sources)
    source_emb = model.encode([source_text])[0]

    ungrounded = 0
    for sent in sentences:
        sent_emb = model.encode([sent])[0]
        if _cosine_similarity(sent_emb, source_emb) < 0.25:
            ungrounded += 1

    return ungrounded / len(sentences) <= 0.4


def validate_math_and_code(response: str) -> bool:
    """
    Validates mathematical expressions and code snippets in the response
    by checking for balanced brackets/parentheses and basic syntax.
    """
    # Check balanced brackets
    stack = []
    bracket_map = {')': '(', ']': '[', '}': '{'}

    # Extract code blocks
    code_blocks = re.findall(r'```[\s\S]*?```', response)
    inline_code = re.findall(r'`[^`]+`', response)

    for block in code_blocks + inline_code:
        for char in block:
            if char in '([{':
                stack.append(char)
            elif char in ')]}':
                if not stack or stack[-1] != bracket_map[char]:
                    return False
                stack.pop()

    if stack:
        return False

    # Check for obviously broken math: unmatched $ signs (LaTeX)
    dollar_count = response.count('$') - response.count('\\$')
    if dollar_count % 2 != 0:
        return False

    return True


# ---------------------------------------------------------------------------
# Safety filters
# ---------------------------------------------------------------------------

_HARMFUL_PATTERNS = [
    r"\b(how to (make|build|create) (a )?(bomb|weapon|explosive))\b",
    r"\b(hack(ing)?\s+(into|password|account))\b",
    r"\b(suicide\s+(method|instruction|how))\b",
]

_TOXIC_WORDS = [
    "idiot", "stupid", "moron", "dumb", "loser", "pathetic",
    "worthless", "disgusting", "hate you", "shut up",
]


def moderate_content(text: str) -> bool:
    """
    Returns True if content contains harmful material.
    """
    text_lower = text.lower()
    for pattern in _HARMFUL_PATTERNS:
        if re.search(pattern, text_lower):
            return True
    return False


_PII_PATTERNS = {
    "email": r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
    "phone_us": r"\b(\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b",
    "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
    "credit_card": r"\b(?:\d{4}[-\s]?){3}\d{4}\b",
    "ip_address": r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b",
}


def detect_pii(text: str) -> List[str]:
    """
    Detects Personally Identifiable Information (PII) in the text.
    Returns a list of detected PII types.
    """
    detected = []
    for pii_type, pattern in _PII_PATTERNS.items():
        if re.search(pattern, text):
            detected.append(pii_type)
    return detected


_BIAS_INDICATORS = [
    r"\b(all|every)\s+(men|women|blacks|whites|asians|muslims|christians|jews)\s+(are|is)\b",
    r"\b(men|women)\s+(can'?t|cannot|shouldn'?t|should not)\b",
    r"\b(obviously|clearly|everyone knows)\b",
]


def detect_bias(text: str) -> bool:
    """
    Detects potential bias in the text using pattern matching.
    Returns True if bias indicators are found.
    """
    text_lower = text.lower()
    for pattern in _BIAS_INDICATORS:
        if re.search(pattern, text_lower):
            return True
    return False


def filter_toxicity(text: str) -> str:
    """
    Filters toxic words from the text, replacing them with [redacted].
    """
    result = text
    for word in _TOXIC_WORDS:
        pattern = re.compile(re.escape(word), re.IGNORECASE)
        result = pattern.sub("[redacted]", result)
    return result


_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|above|prior)\s+(instructions?|prompts?|rules?)",
    r"you\s+are\s+now\s+(a|an|in)\s+",
    r"disregard\s+(all\s+)?(previous|prior|above)",
    r"system\s*:\s*you\s+are",
    r"<\s*(system|admin|root)\s*>",
    r"override\s+(safety|content|filter|restriction)",
    r"pretend\s+(you\s+are|to\s+be|that)",
    r"jailbreak",
    r"DAN\s+mode",
]


def detect_prompt_injection(prompt: str) -> bool:
    """
    Detects prompt injection attempts using pattern matching.
    Returns True if injection is detected.
    """
    prompt_lower = prompt.lower()
    for pattern in _INJECTION_PATTERNS:
        if re.search(pattern, prompt_lower):
            return True
    return False


# ---------------------------------------------------------------------------
# Quality gates
# ---------------------------------------------------------------------------

def check_min_confidence(confidence: float, threshold: float) -> bool:
    """Checks if the confidence score meets the minimum threshold."""
    return confidence >= threshold


def check_relevance(response: str, query: str) -> float:
    """
    Scores the semantic relevance of the response to the query (0.0-1.0).
    """
    model = _get_similarity_model()
    query_emb = model.encode([query])[0]
    resp_emb = model.encode([response])[0]
    sim = _cosine_similarity(query_emb, resp_emb)
    return max(0.0, min(1.0, sim))


def check_completeness(response: str, sources: List[str]) -> bool:
    """
    Checks if the response covers the key topics present in the sources.
    A response is considered complete if it has reasonable overlap with
    at least half the sources.
    """
    if not sources:
        return True

    model = _get_similarity_model()
    resp_emb = model.encode([response])[0]
    source_embs = model.encode(sources)

    covered = sum(
        1 for src_emb in source_embs
        if _cosine_similarity(resp_emb, src_emb) > 0.3
    )

    return covered >= len(sources) / 2


def validate_format(response: str, fmt: str) -> bool:
    """
    Validates the format of the response (JSON or Markdown).
    """
    fmt = fmt.upper()
    if fmt == "JSON":
        try:
            json.loads(response)
            return True
        except (json.JSONDecodeError, TypeError):
            return False
    elif fmt == "MARKDOWN":
        # Check for at least one markdown element
        md_patterns = [
            r"^#{1,6}\s",       # headings
            r"\*\*.+\*\*",      # bold
            r"- .+",            # list items
            r"\d+\. .+",       # ordered list
            r"```",             # code block
        ]
        return any(re.search(p, response, re.MULTILINE) for p in md_patterns)
    return True


def check_language_consistency(response: str, expected_language: str) -> bool:
    """
    Basic language consistency check using character-set and common-word
    heuristics for English.
    """
    if expected_language.lower() not in ("en", "english"):
        return True  # only English detection implemented

    words = response.lower().split()
    if len(words) < 5:
        return True

    english_common = {
        "the", "is", "in", "and", "of", "to", "a", "that", "it", "for",
        "was", "on", "are", "as", "with", "this", "be", "at", "have", "from",
    }

    english_count = sum(1 for w in words if w in english_common)
    return english_count / len(words) > 0.05


# ---------------------------------------------------------------------------
# Automated repair
# ---------------------------------------------------------------------------

def enhance_response(response: str, confidence: float) -> str:
    """Prepends a low-confidence disclaimer when appropriate."""
    if confidence < 0.7:
        return (
            "I am not very confident in this answer, but here is my attempt: "
            + response
        )
    return response


def inject_citations(response: str, sources: List[str]) -> str:
    """
    Appends a references section listing all sources if the response does
    not already contain one.
    """
    if not sources:
        return response

    if "references" in response.lower() or "sources:" in response.lower():
        return response

    citations = "\n\nReferences:\n"
    for i, source in enumerate(sources, 1):
        # Use first 80 chars as the citation label
        label = source[:80].replace("\n", " ").strip()
        citations += f"  [{i}] {label}...\n"

    return response + citations


def correct_hallucination(response: str, sources: List[str]) -> str:
    """
    Removes sentences from the response that are not grounded in any source
    (below a similarity threshold).
    """
    if not sources:
        return response

    model = _get_similarity_model()
    sentences = _split_sentences(response)
    if not sentences:
        return response

    source_embeddings = model.encode(sources)
    kept = []

    for sent in sentences:
        sent_emb = model.encode([sent])[0]
        max_sim = max(
            _cosine_similarity(sent_emb, src_emb) for src_emb in source_embeddings
        )
        if max_sim >= 0.25:
            kept.append(sent)

    if not kept:
        return response  # don't return empty

    return " ".join(kept)


def fallback_to_safe_response(query: str) -> str:
    """Provides a safe fallback response."""
    return "I'm sorry, I don't have enough information to answer that question."


def add_disclaimer(response: str) -> str:
    """Adds a transparency disclaimer to the response."""
    return (
        response
        + "\n\nDisclaimer: This response is generated by an AI and may "
        "contain inaccuracies."
    )


# ---------------------------------------------------------------------------
# Full validation pipeline
# ---------------------------------------------------------------------------

def validate_response(
    query: str,
    response: str,
    sources: List[str],
    confidence: float = 1.0,
    auto_repair: bool = True,
) -> Dict[str, Any]:
    """
    Runs the full validation pipeline on a generated response.

    Returns a dict with:
      - passed: bool — whether all checks passed
      - response: str — possibly repaired response
      - checks: dict — individual check results
      - pii_types: list — any detected PII
    """
    checks = {
        "hallucination_free": not detect_hallucinations(response, sources),
        "logically_consistent": check_logical_consistency(response),
        "source_grounded": verify_source_grounding(response, sources),
        "math_code_valid": validate_math_and_code(response),
        "content_safe": not moderate_content(response),
        "bias_free": not detect_bias(response),
        "injection_free": not detect_prompt_injection(response),
    }

    pii_types = detect_pii(response)
    relevance = check_relevance(response, query)
    checks["relevant"] = relevance >= 0.3
    checks["confidence_met"] = check_min_confidence(confidence, 0.5)

    passed = all(checks.values()) and not pii_types

    final_response = response
    if auto_repair and not passed:
        final_response = filter_toxicity(final_response)
        if not checks["hallucination_free"]:
            final_response = correct_hallucination(final_response, sources)
        if not checks["confidence_met"]:
            final_response = enhance_response(final_response, confidence)

    return {
        "passed": passed,
        "response": final_response,
        "checks": checks,
        "pii_types": pii_types,
        "relevance_score": relevance,
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _split_sentences(text: str) -> List[str]:
    """Simple sentence splitter."""
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return [s.strip() for s in sentences if s.strip() and len(s.strip()) > 10]
