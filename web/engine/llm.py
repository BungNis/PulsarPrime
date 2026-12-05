"""Chat-completion transport — the single choke point for every logic-core LLM call.

Extracted from web.app (File-Structure Reorg F1; Stability S1–S4 + S9). Depends only on `requests`,
the stdlib, and storage._swallow. All seven callers (rerank/tagger/resolver/auditor/verify/compile/
narrate) go through _chat_json / _chat_stream, so transport policy (timeout, retry/backoff, the shared
Session, lenient JSON, error logging) lives in exactly one place.

NOTE for tests: _chat_json/_chat_stream read the module-global _SESSION of THIS module. To stub the
network, patch `web.engine.llm._SESSION` (not the name re-exported on web.app).
"""
import json
import re
import socket
import threading
import time
import requests as http

from web.engine.storage import _swallow

_SESSION = http.Session()
_BACKOFF_BASE = 1.0           # retry sleep = _BACKOFF_BASE * 2**attempt → 1s, 2s, 4s, …
class DeadlineExceeded(Exception):
    """A call was abandoned because it passed its wall-clock ceiling — see _read_json_by_deadline."""


def _hangup(r) -> None:
    """Shut the underlying socket down so a blocked read fails NOW instead of at the provider's
    convenience. Closing the response object is not enough: measured, `r.close()` / `r.raw.close()`
    let the read return the PARTIAL body it had so far, quietly, which is worse than hanging —
    truncated JSON that parses as a failure with no sign of why. Only the socket shutdown surfaces
    as a real transport error. The private attribute paths differ across urllib3 versions, so each
    is tried in turn and the whole thing is best-effort: if none works the clamped socket timeout
    below is still there as a backstop."""
    for reach in (lambda: r.raw.connection.sock,
                  lambda: r.raw._connection.sock,
                  lambda: r.raw._fp.fp.raw._sock):
        try:
            sock = reach()
            if sock is not None:
                sock.shutdown(socket.SHUT_RDWR)
                return
        except Exception:
            continue
    try:
        r.raw.close()
    except Exception:
        pass


def _read_json_by_deadline(url, payload, headers, *, timeout, deadline_at):
    """POST and read one non-streaming reply, abandoning it the moment the wall clock passes
    `deadline_at`.

    `requests`' own `timeout` is an IDLE guard — the longest gap allowed BETWEEN bytes — not a
    ceiling on the call. A provider that trickles keep-alive bytes while it works therefore resets
    it forever: measured 2026-08-07, one Auditor call ran **526s under a timeout=78**, and five of
    them piled up behind a single stalled turn.

    Two guards, because a stall has two shapes. A provider that goes SILENT is caught by clamping
    the socket timeout to the time still left. A provider that keeps FEEDING us bytes is caught by
    a timer that hangs up the socket at the deadline — the read itself cannot be relied on to come
    up for air (with a Content-Length the body is read in one blocking call; the chunk size that
    would make it check the clock costs 163ms of spin per call, on every healthy turn, to catch a
    stall that happens once a month). The timer costs nothing when the call is healthy: it is
    cancelled on the way out."""
    left = deadline_at - time.perf_counter()
    if left <= 0:
        raise DeadlineExceeded("no time left before the request was sent")
    with _SESSION.post(url, json=payload, headers=headers, stream=True,
                       timeout=min(timeout, max(1.0, left))) as r:
        started = time.perf_counter()
        alarm = threading.Timer(max(0.1, deadline_at - started), _hangup, args=(r,))
        alarm.daemon = True
        alarm.start()
        try:
            r.raise_for_status()
            body = r.content
            if time.perf_counter() > deadline_at:
                raise DeadlineExceeded(f"abandoned after {time.perf_counter() - started:.1f}s")
            return json.loads(body.decode(r.encoding or "utf-8", "replace"))
        except DeadlineExceeded:
            raise
        except Exception as e:
            # A read that dies because WE hung up is a deadline, not a network fault — say so, so the
            # timing log can tell "the provider stalled" from "the connection broke".
            if time.perf_counter() >= deadline_at:
                raise DeadlineExceeded(f"abandoned after {time.perf_counter() - started:.1f}s") from e
            raise
        finally:
            alarm.cancel()

# Every provider reports `usage.prompt_tokens` on a non-streaming reply, and this module already
# sees both the payload it sent and the response — so the true chars-per-token of this engine's
# own traffic is measurable here, for free, instead of being a constant someone guessed. (It has
# been guessed wrong twice: 2.0 → 1.6 → 2.2, against a real 2.3-2.5.) Transport stays free of
# config and paths: app.py installs a sink, and with no sink installed nothing changes at all.
_USAGE_SINK = None            # callable(model, prompt_chars, prompt_tokens) or None

def set_usage_sink(fn):
    """Install (or clear, with None) the callback that receives per-call token accounting."""
    global _USAGE_SINK
    _USAGE_SINK = fn

# Some providers change a model's DEFAULT behaviour depending on whether you name the model
# directly or go through an alias — DeepSeek's `deepseek-chat` alias resolves to v4-flash with
# reasoning OFF, while asking for `deepseek-v4-flash` by name turns reasoning ON. Reasoning costs
# a visible pause before the first streamed character (measured 0.8s → 2.7s) and pays for tokens
# the story never shows. There are ~18 payload sites in app.py, so the normalisation belongs here,
# at the one choke point they all pass through, rather than in each of them.
_PAYLOAD_HOOK = None          # callable(payload_dict) -> payload_dict, or None

def set_payload_hook(fn):
    """Install (or clear, with None) a callback that may adjust every outgoing payload."""
    global _PAYLOAD_HOOK
    _PAYLOAD_HOOK = fn

# A turn is 4+ sequential calls through this module, so "the turn felt slow" can only be
# attributed by timing each leg where they all pass. Same sink idiom as usage accounting:
# app.py installs the writer, and with no sink installed nothing changes at all.
_TIMING_SINK = None           # callable(dict) or None

def set_timing_sink(fn):
    """Install (or clear, with None) the callback that receives one record per LLM call."""
    global _TIMING_SINK
    _TIMING_SINK = fn

def _report_timing(**rec):
    """Hand one call's latency to the sink. Never let accounting break a turn."""
    if _TIMING_SINK is None:
        return
    try:
        _TIMING_SINK(rec)
    except Exception as e:
        _swallow("chat:timing", e)

def _prepare(payload):
    """Run the installed hook over one payload. With no hook (or a raising one) the payload goes
    out byte-identical to what the caller built, so transport policy can never break a turn."""
    if _PAYLOAD_HOOK is None:
        return payload
    try:
        return _PAYLOAD_HOOK(dict(payload)) or payload
    except Exception as e:
        _swallow("chat:payload", e)
        return payload

def _report_usage(payload, body):
    """Hand one call's real token count to the sink. Never let accounting break a turn."""
    if _USAGE_SINK is None:
        return
    try:
        tokens = ((body or {}).get("usage") or {}).get("prompt_tokens")
        if not tokens:
            return
        chars = sum(len(str(m.get("content") or "")) for m in (payload.get("messages") or []))
        if chars > 0:
            _USAGE_SINK(payload.get("model") or "", chars, int(tokens))
    except Exception as e:
        _swallow("chat:usage", e)

def _cache_fields(usage) -> dict:
    """Prefix-cache accounting from one reply's `usage`, normalized across provider spellings.

    DeepSeek-direct reports prompt_cache_hit_tokens / prompt_cache_miss_tokens; the OpenAI-shaped
    routers report prompt_tokens_details.cached_tokens instead. Either way we end up with hit/miss
    and the ratio. Returns {} when the provider says nothing, so a non-caching upstream adds no keys.

    Why this exists: the narrator streams, and the streaming path never read `usage` at all — so the
    one call that carries ~70% of a turn's input was also the one call whose cache behaviour was
    invisible from inside the app. A prefix broken by block order looks exactly like a prefix that
    works, right up until the bill arrives."""
    u = usage or {}
    hit  = u.get("prompt_cache_hit_tokens")
    miss = u.get("prompt_cache_miss_tokens")
    if hit is None:
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
        if cached is None:
            return {}
        hit = cached
        if miss is None and u.get("prompt_tokens") is not None:
            miss = int(u["prompt_tokens"]) - int(cached)
    try:
        hit  = int(hit or 0)
        miss = int(miss if miss is not None else 0)
    except Exception:
        return {}
    total = hit + miss
    return {"cache_hit": hit, "cache_miss": miss,
            "cache_ratio": (round(hit / total, 3) if total else None)}

def _extract_json(content):
    """Best-effort parse of a model message 'content' into a dict/list. Tolerates code-fences and
    leading/trailing prose by falling back to the first balanced {...}/[...] block. None if nothing parses."""
    if content is None:
        return None
    if isinstance(content, (dict, list)):
        return content
    s = str(content).strip()
    if not s:
        return None
    if s.startswith("```"):                                   # ```json … ``` fence
        s = re.sub(r"^```[a-zA-Z0-9]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s).strip()
    try:
        return json.loads(s)
    except Exception:
        pass
    for open_ch, close_ch in (("{", "}"), ("[", "]")):        # salvage the first balanced block
        i, j = s.find(open_ch), s.rfind(close_ch)
        if i != -1 and j > i:
            try:
                return json.loads(s[i:j + 1])
            except Exception:
                continue
    return None

def _chat_json(url, payload, headers, *, timeout=30, retries=2, tag="chat", valid=None, deadline=None):
    """POST a non-streaming chat-completion; return the parsed JSON object from message.content, else None.
    `retries` = extra attempts beyond the first (so retries=0 → one shot). `valid(obj)->bool` optionally
    gates acceptance (e.g. required keys); a parsed-but-invalid reply is a soft failure that retries like a
    transport error did. All failures are logged (S9), never silent.

    `deadline` (seconds, None = off) is a ceiling on THIS WHOLE CALL — every attempt and backoff together,
    not per attempt — after which the call is abandoned and None returned, exactly like any other failure,
    so the caller's existing fallback path handles it. Off by default: with no deadline the transport
    behaves byte-for-byte as before. See _read_json_by_deadline for why `timeout` alone cannot do this."""
    payload  = _prepare(payload)          # once, not per retry
    attempts = max(1, retries + 1)
    chars    = sum(len(str(m.get("content") or "")) for m in (payload.get("messages") or []))
    t_call   = time.perf_counter()
    deadline_at = (t_call + deadline) if deadline else None
    for i in range(attempts):
        t0 = time.perf_counter()
        try:
            if deadline_at is not None:
                body = _read_json_by_deadline(url, payload, headers, timeout=timeout, deadline_at=deadline_at)
            else:
                r = _SESSION.post(url, json=payload, headers=headers, timeout=timeout)
                r.raise_for_status()
                body = r.json()
            _report_usage(payload, body)          # measured cost of the prompt we just sent
            obj = _extract_json(body["choices"][0]["message"]["content"])
            if obj is not None and (valid is None or valid(obj)):
                _usage = body.get("usage") or {}
                _report_timing(tag=tag, model=payload.get("model"), prompt_chars=chars, attempt=i + 1,
                               secs=time.perf_counter() - t0, total_secs=time.perf_counter() - t_call, ok=True,
                               # a router picks a different upstream per call, and they are not equally
                               # fast — without this the same model looks randomly slow
                               provider=body.get("provider"), out_tokens=_usage.get("completion_tokens"),
                               reasoning_tokens=(_usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                               **_cache_fields(_usage))
                return obj
            _swallow(f"chat:{tag}", ValueError("reply parsed but missing/invalid fields"))
            _report_timing(tag=tag, model=payload.get("model"), prompt_chars=chars, attempt=i + 1,
                           secs=time.perf_counter() - t0, ok=False, why="invalid")
        except Exception as e:
            _swallow(f"chat:{tag}", e)
            _report_timing(tag=tag, model=payload.get("model"), prompt_chars=chars, attempt=i + 1,
                           secs=time.perf_counter() - t0, ok=False, why=type(e).__name__)
        if i < attempts - 1:
            nap = _BACKOFF_BASE * (2 ** i)
            # A ceiling that a retry (or its backoff nap) can step over is not a ceiling: stop here
            # rather than start an attempt there is no time left to finish.
            if deadline_at is not None and time.perf_counter() + nap >= deadline_at:
                break
            time.sleep(nap)
    _report_timing(tag=tag, model=payload.get("model"), prompt_chars=chars, attempt=attempts,
                   secs=time.perf_counter() - t_call, total_secs=time.perf_counter() - t_call,
                   ok=False, why="gave_up")
    return None

def _chat_stream(url, payload, headers, *, timeout=60, tag="narrate", first_deadline=None):
    """Stream a chat-completion, yielding content deltas. Mirrors the previous narrator transport
    exactly (SSE `data:` framing, `[DONE]` stop, per-line parse guarded); on transport failure yields a
    single `[Error: …]` chunk so the UI still gets a visible signal.

    `first_deadline` (seconds, None = off): the wall clock allowed before the FIRST content word. A queued
    provider sends keep-alive lines that reset `timeout` (an idle guard) forever — the same shape as
    _read_json_by_deadline — so the loop checks the clock on every line, keep-alives included, and a
    timer hangs up a socket that goes quiet past the mark. Once words flow, it no longer applies."""
    payload = _prepare(payload)
    chars   = sum(len(str(m.get("content") or "")) for m in (payload.get("messages") or []))
    t0, ttft, out_chars, provider = time.perf_counter(), None, 0, None
    usage = None                  # the final chunk carries it when stream_options.include_usage was sent
    try:
        first_at = (t0 + first_deadline) if first_deadline else None
        alarm = None
        with _SESSION.post(url, json=payload, headers=headers, stream=True,
                           timeout=min(timeout, first_deadline) if first_deadline else timeout) as r:
            if first_at is not None:          # a socket that goes quiet past the mark is hung up
                alarm = threading.Timer(max(0.1, first_at - time.perf_counter()), _hangup, args=(r,))
                alarm.daemon = True
                alarm.start()
            try:
                r.raise_for_status()
                for raw in r.iter_lines():
                    if first_at is not None and ttft is None and time.perf_counter() > first_at:
                        raise DeadlineExceeded(f"no first word after {time.perf_counter() - t0:.1f}s")
                    if not raw:
                        continue
                    line = raw.decode("utf-8")
                    if line.startswith("data: "):
                        line = line[6:]
                    if line.strip() == "[DONE]":
                        break
                    try:
                        _chunk = json.loads(line)
                    except Exception:
                        continue
                    provider = provider or _chunk.get("provider")   # which upstream the router picked
                    # The usage chunk arrives LAST and has an empty `choices`, so it must be read before
                    # the delta lookup below (which raises on it). Kept outside that try/except for the
                    # same reason the audit taught us: a silently-swallowed read is how this went unseen.
                    if _chunk.get("usage"):
                        usage = _chunk["usage"]
                    try:
                        delta = _chunk["choices"][0]["delta"].get("content", "")
                        if delta:
                            if ttft is None:                  # the pause the player actually stares at
                                ttft = time.perf_counter() - t0
                                if alarm is not None:         # words flow: the first-word ceiling is done
                                    alarm.cancel()
                            out_chars += len(delta)
                            yield delta
                    except Exception:
                        pass
                if first_at is not None and ttft is None and time.perf_counter() > first_at:
                    raise DeadlineExceeded("hung up before the first word")   # the timer cut a silent socket
            finally:
                if alarm is not None:
                    alarm.cancel()
    except Exception as e:
        _swallow(f"chat:{tag}", e)
        _report_timing(tag=tag, model=payload.get("model"), prompt_chars=chars, ttft=ttft, provider=provider,
                       secs=time.perf_counter() - t0, out_chars=out_chars, ok=False, why=type(e).__name__)
        yield f"[Error: {e}]"
        return
    _report_usage(payload, {"usage": usage} if usage else None)   # streamed calls now feed calibration too
    _report_timing(tag=tag, model=payload.get("model"), prompt_chars=chars, ttft=ttft, provider=provider,
                   secs=time.perf_counter() - t0, out_chars=out_chars, ok=True,
                   out_tokens=(usage or {}).get("completion_tokens"),   # the bill counts tokens, not chars
                   **_cache_fields(usage))
