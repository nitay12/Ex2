"""LLM adapter.

One provider with a server-side key serves live clarifications, question
grouping, the lesson report and homework review. The real implementation
talks to any OpenAI-compatible Chat Completions endpoint (OpenAI, Gemini's
OpenAI-compatible endpoint, Groq, a local server ...).
"""
from __future__ import annotations

import json
import os
from typing import Any, Protocol

import httpx


class AdapterError(Exception):
    """Raised by adapters on any failure (network, quota, bad output, not configured)."""


class LLM(Protocol):
    def clarify(self, question: str, topic: str, context: str) -> str | None:
        """Short private clarification for a live question, or None if nothing useful."""

    def group_questions(self, questions: list[dict]) -> list[dict]:
        """[{id, text}] -> [{label, ids: [...]}]"""

    def summarize(self, transcript: str, topics: list[str]) -> str: ...

    def suggest_topics(self, segments: list[dict]) -> list[dict]:
        """[{start, end, text}] -> [{name, start}] (start = seconds into recording)"""

    def draft_answer(self, question: str, transcript: str, slides: str) -> str: ...

    def topic_summary(self, topic: str, transcript: str, slides: str) -> str: ...

    def summarize_slides(self, slides: str, topics: list[str]) -> str: ...

    def review_submission(self, requirements: str, criteria: list[str], solution: str,
                          submission: str, peers: list[str]) -> dict:
        """-> {score, summary, peer_comparison_paragraph, comparison_table, criteria}"""


class NullLLM:
    """Used when no provider is configured: every call fails, so fallbacks run."""

    def _fail(self, *a, **k):
        raise AdapterError("LLM not configured (set NOCHACH_LLM_API_KEY)")

    clarify = group_questions = summarize = summarize_slides = suggest_topics = _fail
    draft_answer = topic_summary = review_submission = _fail


SYSTEM = (
    "You are a teaching assistant inside a university classroom app. "
    "Students and the lecturer speak Hebrew; always write user-facing text in Hebrew. "
    "Reply ONLY with a JSON object matching the requested shape."
)


def _clip(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[:limit] + "\n...[truncated]"


class OpenAICompatibleLLM:
    def __init__(self, api_key: str, base_url: str, model: str, timeout: float = 60.0):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> "OpenAICompatibleLLM | NullLLM":
        key = os.environ.get("NOCHACH_LLM_API_KEY", "")
        if not key:
            return NullLLM()
        return cls(
            api_key=key,
            base_url=os.environ.get("NOCHACH_LLM_BASE_URL",
                                    "https://generativelanguage.googleapis.com/v1beta/openai"),
            model=os.environ.get("NOCHACH_LLM_MODEL", "gemini-2.5-flash"),
        )

    @classmethod
    def from_settings(cls, settings) -> "OpenAICompatibleLLM | NullLLM":
        from ..config import read_ai_config
        cfg = read_ai_config(settings)
        key = (cfg.get("llm_api_key") or os.environ.get("NOCHACH_LLM_API_KEY", "")).strip()
        if not key:
            return NullLLM()
        base_url = (cfg.get("llm_base_url") or os.environ.get(
            "NOCHACH_LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")).strip()
        model = (cfg.get("llm_model") or os.environ.get("NOCHACH_LLM_MODEL", "gemini-2.5-flash")).strip()
        return cls(api_key=key, base_url=base_url, model=model)

    def _json(self, prompt: str, timeout: float | None = None) -> Any:
        try:
            r = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "messages": [{"role": "system", "content": SYSTEM},
                                 {"role": "user", "content": prompt}],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.2,
                },
                timeout=timeout or self.timeout,
            )
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
            content = content.strip()
            if content.startswith("```"):
                content = content.strip("`")
                content = content[content.find("{"):]
            return json.loads(content)
        except AdapterError:
            raise
        except Exception as exc:  # network, HTTP, parsing
            raise AdapterError(str(exc)) from exc

    def clarify(self, question: str, topic: str, context: str) -> str | None:
        data = self._json(
            "A student asked this question anonymously during a lecture.\n"
            f"Current topic: {topic}\nLesson context (may be empty):\n{_clip(context, 6000)}\n\n"
            f"Question: {question}\n\n"
            "If you can give a short helpful clarification (max 2 sentences, e.g. "
            "'Did you mean X? It was covered on the previous slide'), return it. "
            "Do not answer exam-style; just clarify. If unsure, return null.\n"
            'Shape: {"clarification": string|null}',
            timeout=15,
        )
        text = data.get("clarification")
        return text.strip() if isinstance(text, str) and text.strip() else None

    def group_questions(self, questions: list[dict]) -> list[dict]:
        listing = "\n".join(f"{q['id']}: {q['text']}" for q in questions)
        data = self._json(
            "Group these anonymous student questions by theme. Every id must appear in "
            "exactly one group. Give each group a short Hebrew label.\n"
            f"{listing}\n"
            'Shape: {"groups": [{"label": string, "ids": [int]}]}',
            timeout=30,
        )
        groups = data.get("groups")
        if not isinstance(groups, list):
            raise AdapterError("bad grouping output")
        return groups

    def summarize(self, transcript: str, topics: list[str]) -> str:
        data = self._json(
            "Summarise this lecture transcript for the lecturer in Hebrew (bullet points, "
            f"by topic if possible). Topics: {topics}\n\nTranscript:\n{_clip(transcript, 60000)}\n"
            'Shape: {"summary": string}'
        )
        return str(data["summary"])

    def suggest_topics(self, segments: list[dict]) -> list[dict]:
        listing = "\n".join(f"[{int(s['start'])}s] {s['text']}" for s in segments)
        data = self._json(
            "Split this lecture transcript into 2-8 topics. For each topic give a short "
            "Hebrew name and the start time in seconds (first topic starts at 0).\n"
            f"{_clip(listing, 60000)}\n"
            'Shape: {"topics": [{"name": string, "start": number}]}'
        )
        return list(data["topics"])

    def draft_answer(self, question: str, transcript: str, slides: str) -> str:
        data = self._json(
            "Draft a short, correct answer (Hebrew) to a student's question, based only on "
            "the lecture transcript and slides. If they don't contain the answer, say so.\n"
            f"Question: {question}\n\nTranscript:\n{_clip(transcript, 40000)}\n\n"
            f"Slides:\n{_clip(slides, 15000)}\n"
            'Shape: {"answer": string}'
        )
        return str(data["answer"])

    def topic_summary(self, topic: str, transcript: str, slides: str) -> str:
        data = self._json(
            f"Many students did not understand the topic '{topic}'. Write a focused, clear "
            "Hebrew summary that re-explains it step by step with one example, based on the "
            f"transcript and slides.\n\nTranscript:\n{_clip(transcript, 40000)}\n\n"
            f"Slides:\n{_clip(slides, 15000)}\n"
            'Shape: {"summary": string}'
        )
        return str(data["summary"])

    def summarize_slides(self, slides: str, topics: list[str]) -> str:
        data = self._json(
            "Summarise these uploaded lecture slides / presentation in clear, structured Hebrew "
            "(bullet points organised by slide/topic, key concepts, definitions, formulas/examples, "
            f"and main takeaways). Lesson topics (if any): {topics}\n\nSlides:\n{_clip(slides, 60000)}\n"
            'Shape: {"summary": string}'
        )
        return str(data["summary"])

    def review_submission(self, requirements, criteria, solution, submission, peers) -> dict:
        peer_text = "\n\n".join(f"--- Peer submission {i + 1} ---\n{_clip(p, 8000)}"
                                for i, p in enumerate(peers)) or "(No peer submissions available)"
        data = self._json(
            "Perform a deep review of an anonymous homework submission against the lecturer's solution "
            "and the anonymized peer submissions from the class. Give a numeric score (0-100) AND "
            "explicitly compare this student's solution to the average and best solutions in the class.\n"
            "1. Give an overall numeric score (integer 0-100).\n"
            "2. For each criterion, choose status met / partial / missing and write a concise Hebrew comment and suggestion.\n"
            "3. Write `peer_comparison_paragraph`: a dedicated Hebrew paragraph explicitly comparing this student's "
            "solution against the class average and the strongest peer solutions.\n"
            "4. Build `comparison_table`: an array of rows comparing key aspects (`aspect`, `student_solution`, "
            "`class_average`, `best_solution`) in Hebrew.\n\n"
            f"Requirements:\n{_clip(requirements, 6000)}\n\nCriteria: {json.dumps(criteria, ensure_ascii=False)}\n\n"
            f"Lecturer solution:\n{_clip(solution, 15000)}\n\n{peer_text}\n\n"
            f"--- Submission to review ---\n{_clip(submission, 20000)}\n\n"
            'Shape: {"score": number, "summary": string, "peer_comparison_paragraph": string, '
            '"comparison_table": [{"aspect": string, "student_solution": string, '
            '"class_average": string, "best_solution": string}], '
            '"criteria": [{"criterion": string, "status": "met"|"partial"|"missing", '
            '"comment": string, "suggestion": string}]}'
        )
        if not isinstance(data.get("criteria"), list):
            raise AdapterError("bad review output")
        return data
