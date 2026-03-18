import json
import time
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

import requests


@dataclass(frozen=True)
class AmoConfig:
    domain: str
    access_token: str


def _load_config() -> AmoConfig:
    with open("tokens.json", "r", encoding="utf-8") as f:
        tokens = json.load(f)
    access_token = tokens.get("access_token")
    if not access_token:
        raise RuntimeError("tokens.json: missing access_token")
    return AmoConfig(domain="cleverence", access_token=access_token)


def _headers(cfg: AmoConfig) -> Dict[str, str]:
    return {"Authorization": f"Bearer {cfg.access_token}", "Content-Type": "application/json"}


def _get(
    cfg: AmoConfig,
    path: str,
    params: Optional[Dict[str, Any]] = None,
    *,
    max_attempts: int = 4,
) -> Dict[str, Any]:
    url = f"https://{cfg.domain}.amocrm.ru{path}"
    last_err: Optional[Exception] = None

    for attempt in range(1, max_attempts + 1):
        try:
            r = requests.get(url, headers=_headers(cfg), params=params, timeout=60)

            if r.status_code == 204:
                return {}

            if r.status_code in (429, 500, 502, 503, 504):
                retry_after = r.headers.get("Retry-After")
                sleep_s = float(retry_after) if retry_after and retry_after.isdigit() else (0.7 * attempt)
                time.sleep(min(5.0, sleep_s))
                continue

            r.raise_for_status()
            try:
                return r.json()
            except Exception as e:
                snippet = (r.text or "")[:400]
                raise RuntimeError(
                    f"Non-JSON response for GET {path} (status={r.status_code}). "
                    f"First 400 chars: {snippet!r}"
                ) from e
        except Exception as e:
            last_err = e
            time.sleep(0.4 * attempt)

    raise RuntimeError(f"Failed GET {path} after {max_attempts} attempts") from last_err


def _iter_recent_leads(cfg: AmoConfig, limit: int = 100) -> Iterable[Dict[str, Any]]:
    data = _get(cfg, "/api/v4/leads", params={"limit": limit, "order[updated_at]": "desc"})
    for lead in data.get("_embedded", {}).get("leads", []):
        yield lead


def _get_lead_notes(cfg: AmoConfig, lead_id: int, limit: int = 250) -> List[Dict[str, Any]]:
    data = _get(cfg, f"/api/v4/leads/{lead_id}/notes", params={"limit": limit})
    return data.get("_embedded", {}).get("notes", [])


CALLISH_NOTE_TYPES = {
    "call_in",
    "call_out",
    "call",
    "phone_call",
    "voximplant_call",
    "sip_call",
    "call_tracking",
}


def _stringify(x: Any) -> str:
    if x is None:
        return ""
    if isinstance(x, str):
        return x
    try:
        return json.dumps(x, ensure_ascii=False)
    except Exception:
        return str(x)


def _looks_like_call_or_transcript(note: Dict[str, Any]) -> Tuple[bool, List[str]]:
    reasons: List[str] = []

    note_type = (note.get("note_type") or "").lower()
    if note_type in CALLISH_NOTE_TYPES or "call" in note_type or "phone" in note_type or "voximplant" in note_type:
        reasons.append(f"note_type={note_type}")

    params = note.get("params") or {}
    txt = " ".join(
        [
            _stringify(note.get("text")),
            _stringify(params),
        ]
    ).lower()
    keywords = [
        "звон",
        "call",
        "phone",
        "record",
        "recording",
        "mp3",
        "wav",
        "voximplant",
        "uis",
        "mango",
        "zadarma",
        "sip",
        "pbx",
        "telephony",
        "transcrib",
        "расшифров",
        "stt",
        "speech",
        "dialog",
    ]
    hit = [k for k in keywords if k in txt]
    if hit:
        reasons.append("kw=" + ",".join(sorted(set(hit))))

    return (len(reasons) > 0), reasons


def _extract_possible_call_ids(note: Dict[str, Any]) -> Dict[str, Any]:
    params = note.get("params") or {}
    out: Dict[str, Any] = {}
    for key in [
        "call_id",
        "id",
        "uuid",
        "external_id",
        "record_id",
        "recording_id",
        "link",
        "url",
        "recording_url",
        "download_url",
        "transcription",
        "recognized_text",
        "text",
        "dialog",
        "stt",
    ]:
        if key in params:
            out[f"params.{key}"] = params.get(key)
    return out


def main():
    cfg = _load_config()

    found: List[Dict[str, Any]] = []
    scanned = 0

    for lead in _iter_recent_leads(cfg, limit=120):
        scanned += 1
        lead_id = int(lead["id"])
        notes = _get_lead_notes(cfg, lead_id, limit=250)

        matches: List[Dict[str, Any]] = []
        for n in notes:
            ok, reasons = _looks_like_call_or_transcript(n)
            if not ok:
                continue
            matches.append(
                {
                    "note_id": n.get("id"),
                    "note_type": n.get("note_type"),
                    "created_at": n.get("created_at"),
                    "created_by": n.get("created_by"),
                    "updated_by": n.get("updated_by"),
                    "responsible_user_id": n.get("responsible_user_id"),
                    "reasons": reasons,
                    "extracted": _extract_possible_call_ids(n),
                }
            )

        if matches:
            found.append(
                {
                    "lead_id": lead_id,
                    "lead_name": lead.get("name"),
                    "updated_at": lead.get("updated_at"),
                    "responsible_user_id": lead.get("responsible_user_id"),
                    "matches": matches,
                }
            )

        if len(found) >= 10:
            break

        # very light pacing
        time.sleep(0.15)

    result = {"scanned_leads": scanned, "found_leads": len(found), "items": found}
    with open("output/calls_and_transcripts_found.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

