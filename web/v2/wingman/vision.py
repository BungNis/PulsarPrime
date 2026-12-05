"""v2 SHAREKIT ④ (12-05 · เคาะ Q10) · can the Wingman's model see a picture, and what does it see.

เจ้านาย: "ทำให้รองรับทั้งเอไอที่อ่านรูปได้และไม่ได้ กรณีที่ใช้เอไออ่านรูปไม่ได้อาจจะขึ้นบอกแล้วให้บรรยายหน้าตาแทน" · no new
switch: the answer comes from the model the Wingman already uses (the secondary slot).

    can_see(sec)            → (True|False, why) · OpenRouter: its public model list (input_modalities has "image"),
                              asked once per process · any other host: the model's name (a short list of families that
                              take pictures) · a model that refused a picture once is remembered as blind
    describe(sec, url, ...) → the looks in words (one call · the picture as an OpenAI-style image_url part) or raises
                              Blind (the model would not take it) / VisionError
The picture is the page's shrunk JPEG (≤ 1024 px). The network is touched only when the author attached a picture.
"""
import json
import re
import time

_OR_MODELS = {"at": 0.0, "set": None}
_BLIND = set()
_SEE_NAMES = re.compile(r"(gpt-4o|gpt-4\.1|gpt-5|o3|o4|claude|gemini|gemma-3|grok-4|grok-2-vision|vision|-vl|vl-|llava|"
                        r"pixtral|mistral-small-3|mistral-small-2|mistral-medium|qwen2\.5-vl|qwen3-vl|llama-4|kimi-k2\.5|glm-4\.\dv)",
                        re.I)


class VisionError(RuntimeError):
    pass


class Blind(VisionError):
    pass


def _openrouter(url: str) -> bool:
    return "openrouter.ai" in str(url or "")


def _or_vision_set():
    if _OR_MODELS["set"] is not None and time.time() - _OR_MODELS["at"] < 6 * 3600:
        return _OR_MODELS["set"]
    from web.engine import llm as L
    try:
        r = L._SESSION.get("https://openrouter.ai/api/v1/models", timeout=20)
        r.raise_for_status()
        seen = set()
        for m in r.json().get("data") or []:
            mods = ((m.get("architecture") or {}).get("input_modalities") or [])
            if "image" in mods:
                seen.add(str(m.get("id") or ""))
        _OR_MODELS.update(at=time.time(), set=seen)
        return seen
    except Exception:
        return None


def can_see(sec: dict) -> tuple:
    model = str((sec or {}).get("model") or "").strip()
    if not model or not (sec or {}).get("api_key"):
        return False, "no-model"
    if model in _BLIND:
        return False, "refused-before"
    if _openrouter(sec.get("url")):
        s = _or_vision_set()
        if s is not None:
            return (model in s), ("list" if model in s else "list-no-image")
    return (bool(_SEE_NAMES.search(model)), "name")


ASK = {"th": ("ดูรูปนี้แล้วบรรยายรูปลักษณ์ของตัวละครในรูปเป็นภาษาไทย สำหรับลงการ์ดตัวละคร: เพศที่เห็น ช่วงอายุโดยประมาณ ส่วนสูง/รูปร่าง "
              "ผม ตา ผิว ใบหน้า จุดเด่น และเครื่องแต่งกาย — เฉพาะสิ่งที่เห็นจริงในรูป ไม่เดา ชื่อ นิสัย หรือภูมิหลัง · ถ้ารูปมีหลายคน "
              "บรรยายคนที่เด่นที่สุด · ตอบเป็นย่อหน้าธรรมดา ไม่ต้องมีหัวข้อ"),
       "en": ("Describe the looks of the character in this picture, for a character card: apparent sex, rough age, height/build, "
              "hair, eyes, skin, face, standout features and clothes — only what the picture shows; never guess a name, a "
              "personality or a past · several people: the most prominent one · plain paragraphs, no headings")}


def describe(sec: dict, data_url: str, lang: str = "th", tag: str = "wingman.vision") -> str:
    from web.engine import llm as L
    model = str(sec.get("model") or "")
    payload = {"model": model, "max_tokens": 900, "temperature": 0.3,
               "messages": [{"role": "user", "content": [
                   {"type": "text", "text": ASK.get(lang, ASK["th"])},
                   {"type": "image_url", "image_url": {"url": data_url}}]}]}
    t0 = time.perf_counter()
    try:
        r = L._SESSION.post(sec["url"], json=payload, headers={"Authorization": f"Bearer {sec['api_key']}"}, timeout=120)
    except Exception as ex:
        raise VisionError(f"network: {ex}")
    if r.status_code in (400, 404, 415, 422):
        body = r.text[:400].lower()
        if any(w in body for w in ("image", "vision", "modalit", "multimodal", "content type", "unsupported")):
            _BLIND.add(model)
            raise Blind(model)
        raise VisionError(f"http {r.status_code}: {r.text[:200]}")
    if r.status_code >= 400:
        raise VisionError(f"http {r.status_code}: {r.text[:200]}")
    try:
        body = r.json()
        text = str(((body.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    except Exception:
        raise VisionError("bad reply")
    usage = body.get("usage") or {}
    try:
        L._report_timing(tag=tag, model=model, attempt=1, secs=time.perf_counter() - t0, ok=bool(text),
                         deep=False, out_tokens=usage.get("completion_tokens"), finish=None, reasoning_tokens=None)
    except Exception:
        pass
    if not text:
        raise VisionError("empty")
    return text
