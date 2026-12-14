"""Check every answer against the passages it cites, and flag the ones that can't be confirmed (DAR-748).

Dr. Namian (Dec 8 meeting): every answer should get a second check against
its cited pages before the reader relies on it, and an answer the check can't
confirm should say so plainly, even if that adds a few seconds.

After the answer is final (retry, recite, number recheck done), one more call
gives a judge model the answer and only the passages it cites, each headed
with its document and pages as the answer's prompt shows them, plus the
numbers verify.py found missing from those passages, as hints. The judge
replies with JSON: a verdict (`supported`, `partially_supported` or
`not_supported`), a confidence from 0 to 1, a one-line reason naming the claim
it could not find, and the unsupported claims.

The answer is never changed or dropped. Anything but `supported` at or above
ANSWER_JUDGE_MIN_CONFIDENCE gets a notice above it; a check that could not run
(no OpenAI key, the month's limit reached, an error, a timeout, an unreadable
reply) is reported as "not checked", which the page also says. The judge is
asked only through OpenAI: a free model grading OpenAI's answer is the weaker
reader checking the stronger one, so when OpenAI can't be asked there is no
check rather than a worse one.
"""

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

log = logging.getLogger(__name__)

VERDICTS = ("supported", "partially_supported", "not_supported")
DEFAULT_MIN_CONFIDENCE = 0.7
# A judge call reads about 2,000 tokens and writes about 100; terra replied to the test prompt in
# 1 to 3 s. Past this the visitor gets the answer marked "not checked" instead of waiting longer.
JUDGE_MAX_SECONDS = 8.0
# Less than this left of the request: no check, so the answer isn't held back past the budget.
JUDGE_MIN_SECONDS = 3.0
MAX_REASON_CHARS = 300
MAX_CLAIMS = 5
MAX_CLAIM_CHARS = 200

FLAG_NOTICE = ("This answer could not be fully confirmed against the cited pages. "
               "Please check the source before relying on it.")
NOT_CHECKED_NOTICE = "This answer was not double-checked against the cited pages. Please check the source."

JUDGE_SYSTEM = """You check answers written from North Carolina Department of Transportation (NCDOT) and federal documents. You judge only whether the answer is supported by the passages shown, not whether it is true in general."""

JUDGE_PROMPT = """Question: {question}

Answer to check (its [n] markers cite the passages below):
{answer}

Passages the answer cites:

{passages}
{hints}
Check every factual claim in the answer: each number, unit, condition, requirement and document or page it names. A claim is supported only when a passage above states it, or it follows directly from what a passage states (for example, reading the right row of a table the passage shows). A claim the passages do not state is unsupported, even if it is probably true. Saying that the passages do not cover something is not a claim.

Reply with only this JSON:
{{"verdict": "supported" | "partially_supported" | "not_supported", "confidence": <0 to 1, how sure you are of the verdict>, "reason": "<one sentence; when not supported, name the claim the passages do not support>", "unsupported_claims": ["<claim>", ...]}}"""

HINTS = """
An automatic check did not find these numbers in the cited passages (it can miss a number written another way): {numbers}.
"""

_JSON = re.compile(r"\{.*\}", re.DOTALL)


@dataclass
class Verdict:
    """The judge's reading of one answer, or why there is none (`checked` False)."""

    checked: bool
    verdict: Optional[str] = None
    confidence: Optional[float] = None
    reason: str = ""
    unsupported_claims: List[str] = field(default_factory=list)
    model: Optional[str] = None
    # Why the check didn't run or didn't count: "off", "no_key", "budget", "timeout", "error", "unreadable",
    # "no_time". None when it ran.
    skipped: Optional[str] = None
    min_confidence: float = DEFAULT_MIN_CONFIDENCE
    # The judge call's (input, output) tokens as OpenAI counted them, for the cost per question; None when unknown.
    tokens: Optional[List[int]] = None

    @property
    def flagged(self) -> bool:
        """The page shows the "could not be fully confirmed" notice: anything but a confident `supported`."""
        if not self.checked:
            return False
        return not (self.verdict == "supported" and (self.confidence or 0.0) >= self.min_confidence)

    def notice(self) -> Optional[str]:
        """The line the page shows above the answer: the flag, "not checked", or nothing."""
        if not self.checked:
            return NOT_CHECKED_NOTICE
        return FLAG_NOTICE if self.flagged else None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "checked": self.checked,
            "verdict": self.verdict,
            "confidence": self.confidence,
            "reason": self.reason,
            "unsupported_claims": list(self.unsupported_claims),
            "flagged": self.flagged,
            "notice": self.notice(),
            "model": self.model,
            "skipped": self.skipped,
            "min_confidence": self.min_confidence,
            "tokens": list(self.tokens) if self.tokens else None,
        }


def not_checked(why: str, min_confidence: float = DEFAULT_MIN_CONFIDENCE) -> Verdict:
    return Verdict(checked=False, skipped=why, min_confidence=min_confidence)


def _clip(text: Any, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def parse(reply: str, min_confidence: float = DEFAULT_MIN_CONFIDENCE) -> Optional[Verdict]:
    """The judge's JSON reply as a Verdict, or None when it can't be read."""
    match = _JSON.search(reply or "")
    try:
        data = json.loads(match.group(0)) if match else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return None
    verdict = str(data.get("verdict") or "").strip().lower().replace(" ", "_").replace("-", "_")
    if verdict not in VERDICTS:
        return None
    try:
        confidence = float(data.get("confidence"))
    except (TypeError, ValueError):
        return None
    if confidence > 1 and confidence <= 100:  # "85" for 0.85
        confidence /= 100
    confidence = min(1.0, max(0.0, confidence))
    claims = data.get("unsupported_claims")
    claims = [_clip(c, MAX_CLAIM_CHARS) for c in claims if str(c or "").strip()] if isinstance(claims, list) else []
    return Verdict(checked=True, verdict=verdict, confidence=round(confidence, 3),
                   reason=_clip(data.get("reason"), MAX_REASON_CHARS), unsupported_claims=claims[:MAX_CLAIMS],
                   min_confidence=min_confidence)


def messages(question: str, answer: str, passages: str, hints: Sequence[str] = ()) -> List[Dict[str, str]]:
    return [
        {"role": "system", "content": JUDGE_SYSTEM},
        {"role": "user", "content": JUDGE_PROMPT.format(
            question=question, answer=answer.strip(), passages=passages,
            hints=HINTS.format(numbers=", ".join(hints)) if hints else "")},
    ]


class Judge:
    """The judge model (an OpenAIClient, never the free fallback) and the confidence a `supported` needs.

    `client` None means the judge is on but OpenAI can't be asked (no key):
    every answer is reported as not checked.
    """

    def __init__(self, client: Any, min_confidence: float = DEFAULT_MIN_CONFIDENCE,
                 max_seconds: float = JUDGE_MAX_SECONDS):
        self.client = client
        self.min_confidence = min_confidence
        self.max_seconds = max_seconds

    async def check(self, question: str, answer: str, passages: str, hints: Sequence[str] = (),
                    timeout: Optional[float] = None) -> Verdict:
        """The verdict on `answer` against `passages` (the cited ones, numbered as the answer cites them)."""
        if self.client is None:
            return not_checked("no_key", self.min_confidence)
        from .llm import LLMError
        from .spend import MONTHLY_LIMIT

        limit = self.max_seconds if timeout is None else min(self.max_seconds, timeout)
        try:
            reply = await asyncio.wait_for(self.client.complete(messages(question, answer, passages, hints)),
                                           timeout=limit)
        except asyncio.TimeoutError:
            log.warning("answer check timed out after %.1fs; answer marked not checked", limit)
            return not_checked("timeout", self.min_confidence)
        except LLMError as exc:
            why = "budget" if exc.user_message == MONTHLY_LIMIT else "error"
            log.warning("answer check failed (%s: %s); answer marked not checked", why, " ".join(str(exc).split())[:160])
            return not_checked(why, self.min_confidence)
        except Exception as exc:  # noqa: BLE001  a failed check costs the check, never the answer
            log.warning("answer check failed (%s); answer marked not checked", exc.__class__.__name__)
            return not_checked("error", self.min_confidence)
        verdict = parse(reply.text, self.min_confidence)
        if verdict is None:
            log.warning("answer check by %s: unreadable reply; answer marked not checked", reply.model)
            return Verdict(checked=False, skipped="unreadable", model=reply.model, min_confidence=self.min_confidence)
        verdict.model = reply.model
        tokens = getattr(self.client, "last_tokens", None)
        verdict.tokens = list(tokens) if tokens else None
        log.info("answer check by %s: %s (%.2f)%s", reply.model, verdict.verdict, verdict.confidence,
                 " flagged" if verdict.flagged else "")
        return verdict


def _counting_client():
    """OpenAIClient that also keeps its last call's token counts (one client per request, so no sharing)."""
    from .llm import OpenAIClient

    class CountingClient(OpenAIClient):
        last_tokens: Optional[List[int]] = None

        async def _after_call(self, messages, usage, written, cut_off):
            tokens, _ = self._tokens(messages, usage, written, cut_off)
            self.last_tokens = [int(tokens[0]), int(tokens[1])]
            await super()._after_call(messages, usage, written, cut_off)

    return CountingClient


def judge_from_settings(settings: Any, ledger: Any = None, transport: Any = None) -> Optional[Judge]:
    """The Judge for the settings: None when ANSWER_JUDGE is off; a Judge without a client when OpenAI has no key.

    The judge's calls go through OpenAIClient with the site's spend ledger, so
    they count against the same monthly limit and stop with it (DAR-715).
    """
    if not getattr(settings, "answer_judge", False):
        return None
    if not settings.openai_api_key:
        return Judge(None, settings.answer_judge_min_confidence)
    # Reasoning off and a low temperature: a verdict, not an essay, and the same one each time.
    client = _counting_client()(settings.openai_api_key, [settings.answer_judge_model], 0.0, "off",
                          transport=transport, ledger=ledger, prices=settings.answer_judge_prices)
    return Judge(client, settings.answer_judge_min_confidence)
