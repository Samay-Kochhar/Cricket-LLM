from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter
from typing import Any

import httpx


@dataclass(frozen=True, slots=True)
class GeminiSelection:
    model_name: str
    reason: str


@dataclass(frozen=True, slots=True)
class GroundedChunk:
    title: str
    uri: str
    excerpt: str | None = None


@dataclass(frozen=True, slots=True)
class GeminiGroundedResult:
    model_name: str
    text: str
    queries: tuple[str, ...]
    chunks: tuple[GroundedChunk, ...]


@dataclass(frozen=True, slots=True)
class GeminiStructuredResult:
    text: str | None
    selected_model: str
    model_version: str | None
    finish_reason: str | None
    latency_ms: float
    prompt_token_count: int | None = None
    output_token_count: int | None = None
    error_kind: str | None = None
    schema_constrained: bool = True
    thoughts_token_count: int | None = None
    total_token_count: int | None = None


@dataclass(slots=True)
class GeminiClient:
    api_key: str | None
    default_model: str
    complex_model: str
    api_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    timeout_seconds: float = 20.0
    approved_model: str | None = None

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def choose_model(self, question: str) -> GeminiSelection:
        if self.approved_model:
            return GeminiSelection(self.approved_model, "Configured Gemini Pro model")
        lowered = question.lower()
        is_complex = any(token in lowered for token in ("compare", "trend", "versus", "creative", "correlation"))
        if is_complex:
            return GeminiSelection(self.complex_model, "Complex analytical query")
        return GeminiSelection(self.default_model, "Standard analytical query")

    def ground_with_google_search(self, question: str, prompt: str) -> GeminiGroundedResult | None:
        if not self.is_configured():
            return None

        selection = self.choose_model(question)
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 1024},
        }
        if self.approved_model and selection.model_name.startswith("gemini-3"):
            payload["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}

        try:
            response = httpx.post(
                f"{self.api_base_url}/models/{selection.model_name}:generateContent",
                headers={"x-goog-api-key": self.api_key or "", "Content-Type": "application/json"},
                json=payload,
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
        except httpx.HTTPError:
            return None

        return self.parse_grounded_result(response.json(), selection.model_name)

    def generate_text(self, prompt: str, prefer_complex: bool = False) -> str | None:
        if not self.is_configured():
            return None

        model_name = self.approved_model or (self.complex_model if prefer_complex else self.default_model)
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 1024},
        }
        if self.approved_model and model_name.startswith("gemini-3"):
            payload["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}

        try:
            response = httpx.post(
                f"{self.api_base_url}/models/{model_name}:generateContent",
                headers={"x-goog-api-key": self.api_key or "", "Content-Type": "application/json"},
                json=payload,
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
        except httpx.HTTPError:
            return None

        candidates = response.json().get("candidates")
        if not isinstance(candidates, list) or not candidates:
            return None
        candidate = candidates[0]
        if not isinstance(candidate, dict):
            return None
        content = candidate.get("content")
        if not isinstance(content, dict):
            return None
        parts = content.get("parts")
        if not isinstance(parts, list):
            return None
        text = []
        for part in parts:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                text.append(part["text"].strip())
        joined = "\n".join(segment for segment in text if segment)
        return joined or None

    def generate_structured(
        self,
        prompt: str,
        *,
        response_schema: dict[str, Any],
        prefer_complex: bool = False,
        max_output_tokens: int = 2048,
        model_name: str | None = None,
        thinking_level: str | None = None,
    ) -> GeminiStructuredResult:
        model_name = self.approved_model or model_name or (
            self.complex_model if prefer_complex else self.default_model
        )
        started_at = perf_counter()
        if not self.is_configured():
            return GeminiStructuredResult(
                text=None,
                selected_model=model_name,
                model_version=None,
                finish_reason=None,
                latency_ms=(perf_counter() - started_at) * 1000,
                error_kind="not_configured",
            )

        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": max_output_tokens,
                "responseMimeType": "application/json",
                "responseJsonSchema": response_schema,
            },
        }
        if thinking_level is None and self.approved_model and model_name.startswith("gemini-3"):
            thinking_level = "low"
        if thinking_level is not None:
            payload["generationConfig"]["thinkingConfig"] = {"thinkingLevel": thinking_level}
        try:
            response = httpx.post(
                f"{self.api_base_url}/models/{model_name}:generateContent",
                headers={"x-goog-api-key": self.api_key or "", "Content-Type": "application/json"},
                json=payload,
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            response_payload = response.json()
        except httpx.HTTPStatusError as error:
            return GeminiStructuredResult(
                text=None,
                selected_model=model_name,
                model_version=None,
                finish_reason=None,
                latency_ms=(perf_counter() - started_at) * 1000,
                error_kind=f"http_{error.response.status_code}",
            )
        except (httpx.HTTPError, ValueError):
            return GeminiStructuredResult(
                text=None,
                selected_model=model_name,
                model_version=None,
                finish_reason=None,
                latency_ms=(perf_counter() - started_at) * 1000,
                error_kind="request_failed",
            )

        if not isinstance(response_payload, dict):
            return GeminiStructuredResult(
                text=None,
                selected_model=model_name,
                model_version=None,
                finish_reason=None,
                latency_ms=(perf_counter() - started_at) * 1000,
                error_kind="invalid_response",
            )

        candidates = response_payload.get("candidates")
        candidate = candidates[0] if isinstance(candidates, list) and candidates else None
        candidate = candidate if isinstance(candidate, dict) else {}
        content = candidate.get("content") if isinstance(candidate.get("content"), dict) else {}
        parts = content.get("parts") if isinstance(content, dict) else []
        parts = parts if isinstance(parts, list) else []
        text_segments = [
            part["text"].strip()
            for part in parts
            if isinstance(part, dict) and isinstance(part.get("text"), str) and part["text"].strip()
        ]
        usage = response_payload.get("usageMetadata")
        usage = usage if isinstance(usage, dict) else {}
        return GeminiStructuredResult(
            text="\n".join(text_segments) or None,
            selected_model=model_name,
            model_version=(
                response_payload.get("modelVersion")
                if isinstance(response_payload.get("modelVersion"), str)
                else None
            ),
            finish_reason=(
                candidate.get("finishReason") if isinstance(candidate.get("finishReason"), str) else None
            ),
            latency_ms=(perf_counter() - started_at) * 1000,
            prompt_token_count=(
                usage.get("promptTokenCount") if isinstance(usage.get("promptTokenCount"), int) else None
            ),
            output_token_count=(
                usage.get("candidatesTokenCount")
                if isinstance(usage.get("candidatesTokenCount"), int)
                else None
            ),
            error_kind=None if candidate else "empty_response",
            thoughts_token_count=usage.get("thoughtsTokenCount"),
            total_token_count=usage.get("totalTokenCount"),
        )

    @staticmethod
    def parse_grounded_result(payload: dict[str, object], model_name: str) -> GeminiGroundedResult | None:
        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            return None

        candidate = candidates[0]
        if not isinstance(candidate, dict):
            return None

        content = candidate.get("content") if isinstance(candidate.get("content"), dict) else {}
        parts = content.get("parts") if isinstance(content, dict) else []
        text_segments: list[str] = []
        for part in parts if isinstance(parts, list) else []:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                text_segments.append(part["text"].strip())
        text = "\n".join(segment for segment in text_segments if segment)

        grounding_metadata = candidate.get("groundingMetadata")
        if not isinstance(grounding_metadata, dict):
            grounding_metadata = {}

        queries = tuple(
            query
            for query in grounding_metadata.get("webSearchQueries", [])
            if isinstance(query, str) and query.strip()
        )

        excerpt_map = GeminiClient._build_excerpt_map(grounding_metadata.get("groundingSupports"))
        chunks: list[GroundedChunk] = []
        for index, chunk in enumerate(grounding_metadata.get("groundingChunks", [])):
            if not isinstance(chunk, dict):
                continue
            web_chunk = chunk.get("web")
            if not isinstance(web_chunk, dict):
                continue
            uri = web_chunk.get("uri")
            if not isinstance(uri, str) or not uri.strip():
                continue
            title = web_chunk.get("title") if isinstance(web_chunk.get("title"), str) else uri
            excerpt = excerpt_map.get(index)
            chunks.append(GroundedChunk(title=title, uri=uri, excerpt=excerpt))

        if not text and not queries and not chunks:
            return None

        return GeminiGroundedResult(
            model_name=model_name,
            text=text,
            queries=queries,
            chunks=tuple(chunks),
        )

    @staticmethod
    def _build_excerpt_map(raw_supports: object) -> dict[int, str]:
        if not isinstance(raw_supports, list):
            return {}

        excerpts_by_chunk: dict[int, list[str]] = {}
        for support in raw_supports:
            if not isinstance(support, dict):
                continue
            segment = support.get("segment")
            if not isinstance(segment, dict):
                continue
            segment_text = segment.get("text")
            if not isinstance(segment_text, str) or not segment_text.strip():
                continue
            for chunk_index in support.get("groundingChunkIndices", []):
                if isinstance(chunk_index, int):
                    excerpts_by_chunk.setdefault(chunk_index, []).append(segment_text.strip())

        return {
            chunk_index: " ".join(dict.fromkeys(excerpts))
            for chunk_index, excerpts in excerpts_by_chunk.items()
        }
