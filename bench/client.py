"""Engine-agnostic OpenAI-compatible HTTP client for PolyStrata and llama.cpp (INTERFACE.md I5)."""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


def normalize_base_url(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError(f"base_url must start with http:// or https://, got {base_url!r}")
    return url


def _build_headers(api_key: str = "") -> dict[str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def list_models(base_url: str, api_key: str = "", timeout: float = 10.0) -> list[str]:
    url = f"{normalize_base_url(base_url)}/models"
    req = urllib.request.Request(url, headers=_build_headers(api_key), method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        raise ValueError(f"Unexpected /models response format: {data!r}")
    ids: list[str] = []
    for item in data["data"]:
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]:
            ids.append(item["id"])
    return ids


def resolve_model(base_url: str, model: str | None = None, api_key: str = "", timeout: float = 10.0) -> str:
    if model:
        return model
    ids = list_models(base_url, api_key=api_key, timeout=timeout)
    if not ids:
        raise RuntimeError(f"Server at {base_url} returned no models from /models")
    return ids[0]


def build_chat_payload(
    model: str,
    messages: list[dict[str, Any]],
    *,
    temperature: float = 0.0,
    max_tokens: int = 32,
    stream: bool = False,
    disable_thinking: bool = True,
    thinking_field: str = "chat_template_kwargs",
    extra_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not model:
        raise ValueError("model must be non-empty")
    if not isinstance(messages, list) or not messages:
        raise ValueError("messages must be a non-empty list")

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": stream,
    }
    if disable_thinking:
        if thinking_field == "chat_template_kwargs":
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        elif thinking_field == "reasoning_effort":
            payload["reasoning_effort"] = "off"
        elif thinking_field == "none":
            pass
        else:
            raise ValueError(f"Unsupported thinking_field: {thinking_field!r}")
    if extra_body:
        payload.update(extra_body)
    return payload


@dataclass(frozen=True)
class ChatResponse:
    content: str
    reasoning_content: str | None
    model: str
    finish_reason: str | None
    latency_ms: float
    prompt_tokens: int | None
    completion_tokens: int | None
    raw: dict[str, Any]


@dataclass(frozen=True)
class StreamMetrics:
    content: str
    reasoning_content: str
    model: str
    finish_reason: str | None
    ttft_ms: float | None
    total_ms: float
    decode_ms: float | None
    prompt_tokens: int | None
    completion_tokens: int
    chunk_count: int
    decode_tps: float | None
    overall_tps: float | None
    server_timings: dict[str, Any] | None


def chat_completion(
    base_url: str,
    messages: list[dict[str, Any]],
    *,
    model: str | None = None,
    temperature: float = 0.0,
    max_tokens: int = 32,
    disable_thinking: bool = True,
    thinking_field: str = "chat_template_kwargs",
    api_key: str = "",
    timeout: float = 120.0,
    extra_body: dict[str, Any] | None = None,
) -> ChatResponse:
    resolved_model = resolve_model(base_url, model=model, api_key=api_key, timeout=min(timeout, 15.0))
    payload = build_chat_payload(
        resolved_model,
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
        stream=False,
        disable_thinking=disable_thinking,
        thinking_field=thinking_field,
        extra_body=extra_body,
    )
    url = f"{normalize_base_url(base_url)}/chat/completions"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=_build_headers(api_key), method="POST")

    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    latency_ms = (time.perf_counter() - t0) * 1000.0

    choices = raw.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError(f"Missing choices in chat completion response: {raw!r}")
    choice0 = choices[0]
    message = choice0.get("message") if isinstance(choice0, dict) else None
    if not isinstance(message, dict):
        raise ValueError(f"Missing choices[0].message in response: {raw!r}")
    content = message.get("content")
    if content is None:
        content = ""
    if not isinstance(content, str):
        raise ValueError(f"choices[0].message.content must be str, got {type(content).__name__}")

    usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
    return ChatResponse(
        content=content,
        reasoning_content=message.get("reasoning_content") if isinstance(message.get("reasoning_content"), str) else None,
        model=str(raw.get("model") or resolved_model),
        finish_reason=choice0.get("finish_reason") if isinstance(choice0.get("finish_reason"), str) else None,
        latency_ms=round(latency_ms, 3),
        prompt_tokens=usage.get("prompt_tokens") if isinstance(usage.get("prompt_tokens"), int) else None,
        completion_tokens=usage.get("completion_tokens") if isinstance(usage.get("completion_tokens"), int) else None,
        raw=raw,
    )


def stream_chat_completion(
    base_url: str,
    messages: list[dict[str, Any]],
    *,
    model: str | None = None,
    temperature: float = 0.0,
    max_tokens: int = 256,
    disable_thinking: bool = True,
    thinking_field: str = "chat_template_kwargs",
    api_key: str = "",
    timeout: float = 300.0,
    include_usage: bool = True,
    extra_body: dict[str, Any] | None = None,
) -> StreamMetrics:
    resolved_model = resolve_model(base_url, model=model, api_key=api_key, timeout=min(timeout, 15.0))
    merged_extra: dict[str, Any] = dict(extra_body or {})
    if include_usage and "stream_options" not in merged_extra:
        merged_extra["stream_options"] = {"include_usage": True}

    payload = build_chat_payload(
        resolved_model,
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
        stream=True,
        disable_thinking=disable_thinking,
        thinking_field=thinking_field,
        extra_body=merged_extra,
    )
    url = f"{normalize_base_url(base_url)}/chat/completions"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = _build_headers(api_key)
    headers["Accept"] = "text/event-stream"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")

    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    finish_reason: str | None = None
    resp_model = resolved_model
    prompt_tokens: int | None = None
    completion_tokens_usage: int | None = None
    server_timings: dict[str, Any] | None = None
    chunk_count = 0
    first_token_t: float | None = None

    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line or not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                break
            event = json.loads(data_str)
            if isinstance(event.get("model"), str) and event["model"]:
                resp_model = event["model"]
            if isinstance(event.get("timings"), dict):
                server_timings = event["timings"]
            usage = event.get("usage")
            if isinstance(usage, dict):
                if isinstance(usage.get("prompt_tokens"), int):
                    prompt_tokens = usage["prompt_tokens"]
                if isinstance(usage.get("completion_tokens"), int):
                    completion_tokens_usage = usage["completion_tokens"]

            choices = event.get("choices")
            if not isinstance(choices, list) or not choices:
                continue
            c0 = choices[0]
            if not isinstance(c0, dict):
                continue
            if isinstance(c0.get("finish_reason"), str) and c0["finish_reason"]:
                finish_reason = c0["finish_reason"]
            delta = c0.get("delta")
            if not isinstance(delta, dict):
                continue
            piece = delta.get("content")
            rc = delta.get("reasoning_content")
            emitted = False
            if isinstance(piece, str) and piece:
                content_parts.append(piece)
                emitted = True
            if isinstance(rc, str) and rc:
                reasoning_parts.append(rc)
                emitted = True
            if emitted:
                chunk_count += 1
                if first_token_t is None:
                    first_token_t = time.perf_counter()

    t_end = time.perf_counter()
    total_ms = (t_end - t0) * 1000.0
    ttft_ms = (first_token_t - t0) * 1000.0 if first_token_t is not None else None
    decode_ms = (t_end - first_token_t) * 1000.0 if first_token_t is not None else None

    completion_tokens = completion_tokens_usage if completion_tokens_usage is not None else chunk_count
    decode_tps: float | None = None
    if decode_ms is not None and decode_ms > 0 and completion_tokens > 1:
        decode_tps = round((completion_tokens - 1) / (decode_ms / 1000.0), 2)
    elif server_timings and isinstance(server_timings.get("predicted_per_second"), (int, float)):
        decode_tps = round(float(server_timings["predicted_per_second"]), 2)

    overall_tps = round(completion_tokens / (total_ms / 1000.0), 2) if total_ms > 0 and completion_tokens > 0 else None

    return StreamMetrics(
        content="".join(content_parts),
        reasoning_content="".join(reasoning_parts),
        model=resp_model,
        finish_reason=finish_reason,
        ttft_ms=round(ttft_ms, 3) if ttft_ms is not None else None,
        total_ms=round(total_ms, 3),
        decode_ms=round(decode_ms, 3) if decode_ms is not None else None,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        chunk_count=chunk_count,
        decode_tps=decode_tps,
        overall_tps=overall_tps,
        server_timings=server_timings,
    )


def check_determinism(
    base_url: str,
    prompts: list[list[dict[str, Any]]],
    *,
    model: str | None = None,
    max_tokens: int = 32,
    disable_thinking: bool = True,
    thinking_field: str = "chat_template_kwargs",
    api_key: str = "",
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Run the same prompt list twice with temperature=0 and verify exact greedy reproducibility (A1)."""
    resolved_model = resolve_model(base_url, model=model, api_key=api_key, timeout=min(timeout, 15.0))
    run1: list[str] = []
    run2: list[str] = []
    for msgs in prompts:
        r = chat_completion(
            base_url,
            msgs,
            model=resolved_model,
            temperature=0.0,
            max_tokens=max_tokens,
            disable_thinking=disable_thinking,
            thinking_field=thinking_field,
            api_key=api_key,
            timeout=timeout,
        )
        run1.append(r.content)
    for msgs in prompts:
        r = chat_completion(
            base_url,
            msgs,
            model=resolved_model,
            temperature=0.0,
            max_tokens=max_tokens,
            disable_thinking=disable_thinking,
            thinking_field=thinking_field,
            api_key=api_key,
            timeout=timeout,
        )
        run2.append(r.content)

    mismatches = [
        {"index": i, "run1": a, "run2": b}
        for i, (a, b) in enumerate(zip(run1, run2))
        if a != b
    ]
    return {
        "model": resolved_model,
        "count": len(prompts),
        "exact_match": len(mismatches) == 0,
        "mismatches": mismatches,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OpenAI-compatible API client for PolyStrata / llama.cpp")
    ap.add_argument("--base-url", default="http://127.0.0.1:8080/v1")
    ap.add_argument("--model", default=None)
    ap.add_argument("--api-key", default="")
    ap.add_argument("--system", default="Reply concisely.")
    ap.add_argument("--prompt", default=None)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--max-tokens", type=int, default=32)
    ap.add_argument("--stream", action="store_true")
    ap.add_argument("--list-models", action="store_true")
    ap.add_argument(
        "--thinking-field",
        choices=["chat_template_kwargs", "reasoning_effort", "none"],
        default="chat_template_kwargs",
    )
    ap.add_argument("--enable-thinking", action="store_true", help="Do not send thinking-off parameters")
    ap.add_argument("--determinism-eval", default=None, help="JSONL eval file to check greedy determinism")
    ap.add_argument("--determinism-n", type=int, default=10, help="Number of eval prompts to run twice")
    ap.add_argument("--timeout", type=float, default=120.0)
    args = ap.parse_args(argv)

    if args.list_models:
        models = list_models(args.base_url, api_key=args.api_key, timeout=args.timeout)
        print(json.dumps({"models": models}, ensure_ascii=False, indent=2))
        return 0

    if args.determinism_eval:
        prompts: list[list[dict[str, Any]]] = []
        with open(args.determinism_eval, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                prompts.append(row["messages"])
                if len(prompts) >= args.determinism_n:
                    break
        result = check_determinism(
            args.base_url,
            prompts,
            model=args.model,
            max_tokens=args.max_tokens,
            disable_thinking=not args.enable_thinking,
            thinking_field=args.thinking_field,
            api_key=args.api_key,
            timeout=args.timeout,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["exact_match"] else 1

    if not args.prompt:
        ap.error("Provide --prompt, --list-models, or --determinism-eval")

    messages = [
        {"role": "system", "content": args.system},
        {"role": "user", "content": args.prompt},
    ]
    if args.stream:
        m = stream_chat_completion(
            args.base_url,
            messages,
            model=args.model,
            temperature=args.temperature,
            max_tokens=args.max_tokens,
            disable_thinking=not args.enable_thinking,
            thinking_field=args.thinking_field,
            api_key=args.api_key,
            timeout=args.timeout,
        )
        print(
            json.dumps(
                {
                    "model": m.model,
                    "content": m.content,
                    "reasoning_content": m.reasoning_content,
                    "finish_reason": m.finish_reason,
                    "ttft_ms": m.ttft_ms,
                    "total_ms": m.total_ms,
                    "decode_ms": m.decode_ms,
                    "prompt_tokens": m.prompt_tokens,
                    "completion_tokens": m.completion_tokens,
                    "decode_tps": m.decode_tps,
                    "overall_tps": m.overall_tps,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    r = chat_completion(
        args.base_url,
        messages,
        model=args.model,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
        disable_thinking=not args.enable_thinking,
        thinking_field=args.thinking_field,
        api_key=args.api_key,
        timeout=args.timeout,
    )
    print(
        json.dumps(
            {
                "model": r.model,
                "content": r.content,
                "reasoning_content": r.reasoning_content,
                "finish_reason": r.finish_reason,
                "latency_ms": r.latency_ms,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
