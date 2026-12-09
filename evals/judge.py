"""The judge: Ragas metrics plus the attribution check, on a rate-limited endpoint."""

import asyncio
import json
import os
import time
from collections import Counter

os.environ["RAGAS_DO_NOT_TRACK"] = "true"  # before Ragas is imported

import httpx
from openai import AsyncOpenAI
from pydantic import BaseModel
from ragas.embeddings.base import BaseRagasEmbedding
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    AnswerRelevancy,
    ContextPrecision,
    ContextRecall,
    Faithfulness,
)

from northwind_agent.answer import UNKNOWN
from northwind_agent.attribution import missing_numbers, split_claims
from northwind_agent.config import Settings
from northwind_agent.store import dense_model

METRICS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall", "attribution")
RETRY_STATUS = {429, 500, 502, 503, 504}
# Kept low because the free tier limits tokens. Changing either re-scores saved questions.
MAX_TOKENS = 2048
RELEVANCY_QUESTIONS = 1


class JudgeExhausted(RuntimeError):
    """The judge still failed with a rate limit or server error after every retry."""


class PacedTransport(httpx.AsyncBaseTransport):
    """Pauses between calls, retries limits and server errors, records who served each call."""

    def __init__(self, pause: float, retries: int = 5, inner=None, sleep=asyncio.sleep):
        self.pause, self.retries, self.sleep = pause, retries, sleep
        self.inner = inner or httpx.AsyncHTTPTransport()
        self.providers: Counter = Counter()
        self.exhausted = False
        self._last = 0.0
        # Set by the runner: where to log calls, and which metric is calling.
        self.log_path = None
        self.label = ""

    def _log(self, request: httpx.Request, **fields) -> None:
        if self.log_path is None:
            return
        body = json.loads(request.content or b"{}")
        record = {
            "at": time.strftime("%H:%M:%S"),
            "metric": self.label,
            "model": body.get("model"),
            "request_chars": len(request.content),
            "max_tokens": body.get("max_tokens"),
            **fields,
        }
        with self.log_path.open("a") as log:
            log.write(json.dumps(record) + "\n")

    async def _send(self, request: httpx.Request, attempt: int, paused: float) -> httpx.Response:
        start = time.monotonic()
        try:
            response = await self.inner.handle_async_request(request)
            await response.aread()
        except Exception as error:
            seconds = round(time.monotonic() - start, 1)
            self._log(request, attempt=attempt, error=type(error).__name__, seconds=seconds)
            raise
        try:
            body = response.json()
        except ValueError:
            body = {}
        usage = body.get("usage") or {}
        message = (body.get("error") or {}).get("message") if response.status_code != 200 else None
        self._log(
            request,
            attempt=attempt,
            status=response.status_code,
            seconds=round(time.monotonic() - start, 1),
            paused=round(paused, 1),
            provider=response.headers.get("x-routed-via"),
            trail=response.headers.get("x-fallback-trail"),
            retry_after=response.headers.get("retry-after"),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            message=message[:160] if message else None,
        )
        return response

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        for attempt in range(self.retries + 1):
            paused = max(0.0, self._last + self.pause - time.monotonic())
            await self.sleep(paused)
            response = await self._send(request, attempt, paused)
            self._last = time.monotonic()
            if response.status_code not in RETRY_STATUS:
                if response.status_code == 200:
                    self.providers[response.headers.get("x-routed-via", "unknown")] += 1
                return response
            if attempt == self.retries:
                break
            retry_after = response.headers.get("retry-after", "")
            wait = float(retry_after) if retry_after.isdigit() else 10 * 2**attempt
            await self.sleep(min(wait, 120))
        self.exhausted = True
        return response


class LocalEmbeddings(BaseRagasEmbedding):
    """Answer relevancy compares questions with the same local model used for search."""

    def __init__(self, settings: Settings):
        super().__init__()
        self.model = dense_model(settings)

    def embed_text(self, text: str, **kwargs) -> list[float]:
        return next(iter(self.model.embed([text]))).tolist()

    async def aembed_text(self, text: str, **kwargs) -> list[float]:
        return self.embed_text(text)


class Verdict(BaseModel):
    index: int
    reason: str
    supported: bool


class Verdicts(BaseModel):
    verdicts: list[Verdict]


ATTRIBUTION_PROMPT = """For each numbered claim, decide whether it is supported by the text of the
document(s) it cites, shown directly under it. Use only that text. A claim that is true according to
some other document, but not stated in the cited text, is NOT supported. Every part of the claim
must be supported. Return one verdict per claim with its number.

{claims}"""


class Judge:
    def __init__(self, model: str, settings: Settings, pause: float):
        self.model = model
        self.transport = PacedTransport(pause)
        client = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value(),
            http_client=httpx.AsyncClient(transport=self.transport, timeout=180),
            max_retries=0,
        )
        # Reasoning models spend output tokens before the JSON, so leave room for both.
        self.llm = llm_factory(model, client=client, temperature=0, max_tokens=MAX_TOKENS)
        self.settings_tag = (
            f"{model} max_tokens={MAX_TOKENS} relevancy_questions={RELEVANCY_QUESTIONS}"
        )
        self.faithfulness = Faithfulness(llm=self.llm)
        self.relevancy = AnswerRelevancy(
            llm=self.llm, embeddings=LocalEmbeddings(settings), strictness=RELEVANCY_QUESTIONS
        )
        self.precision = ContextPrecision(llm=self.llm)
        self.recall = ContextRecall(llm=self.llm)

    async def attribution(self, answer: str, sources: list[tuple[str, str]]) -> dict:
        """Share of cited claims supported by the document they cite."""
        claims = split_claims(answer)
        if not claims:
            return {"score": None, "claims": []}
        blocks = []
        for number, claim in enumerate(claims, 1):
            cited = "\n".join(text for title, text in sources if title in claim.titles)
            blocks.append(f"Claim {number}: {claim.text}\nCited text:\n<<<\n{cited}\n>>>")
        result = await self.llm.agenerate(
            ATTRIBUTION_PROMPT.format(claims="\n\n".join(blocks)), Verdicts
        )
        by_index = {v.index: v for v in result.verdicts}
        if set(by_index) != set(range(1, len(claims) + 1)):
            raise ValueError("judge did not return one verdict per claim")
        detail = [
            {
                "claim": claim.text,
                "cited": list(claim.titles),
                "supported": by_index[number].supported,
                "reason": by_index[number].reason,
                "numbers_missing": missing_numbers(claim, sources),
            }
            for number, claim in enumerate(claims, 1)
        ]
        return {"score": sum(d["supported"] for d in detail) / len(detail), "claims": detail}

    async def score(
        self,
        question: str,
        answer: str,
        reference: str,
        sources: list[tuple[str, str]],
        only: tuple[str, ...] = METRICS,
        on_result=None,
    ) -> tuple[dict, dict, list]:
        """Returns (scores, errors, attribution detail). A refusal has no claims to judge.

        `on_result(name, value, error, claims)` is called as each metric finishes.
        """
        contexts = [text for _, text in sources]
        refused = answer == UNKNOWN
        calls = {
            "faithfulness": None
            if refused
            else lambda: self.faithfulness.ascore(question, answer, contexts),
            "answer_relevancy": None
            if refused
            else lambda: self.relevancy.ascore(question, answer),
            "context_precision": lambda: self.precision.ascore(question, reference, contexts),
            "context_recall": lambda: self.recall.ascore(question, contexts, reference),
            "attribution": None if refused else lambda: self.attribution(answer, sources),
        }
        scores, errors, claims = {}, {}, []

        def done(name: str, value, error: str | None = None) -> None:
            scores[name] = value
            if error:
                errors[name] = error
            if on_result:
                on_result(name, value, error, claims if name == "attribution" else None)

        for name in only:
            call = calls[name]
            if call is None:
                done(name, None)
                continue
            self.transport.exhausted = False
            self.transport.label = name
            try:
                result = await call()
            except Exception as error:  # one bad metric must not lose the others
                if self.transport.exhausted:
                    raise JudgeExhausted(self.model) from None
                done(name, None, f"{type(error).__name__}: {str(error)[:200]}")
                continue
            if name == "attribution":
                claims = result["claims"]
                done(name, result["score"])
            else:
                value = float(result.value)
                done(name, None if value != value else value)  # NaN means not scorable
        return scores, errors, claims
