import csv
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import requests


@dataclass(frozen=True)
class AmoConfig:
    domain: str
    access_token: str


def load_amo_config(tokens_path: str = "tokens.json", domain: str = "cleverence") -> AmoConfig:
    tokens = json.loads(Path(tokens_path).read_text(encoding="utf-8"))
    access_token = tokens.get("access_token")
    if not access_token:
        raise RuntimeError(f"{tokens_path}: missing access_token")
    return AmoConfig(domain=domain, access_token=access_token)


def headers(cfg: AmoConfig) -> Dict[str, str]:
    return {"Authorization": f"Bearer {cfg.access_token}", "Content-Type": "application/json"}


def get_json(
    cfg: AmoConfig,
    path: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    max_attempts: int = 4,
) -> Dict[str, Any]:
    url = f"https://{cfg.domain}.amocrm.ru{path}"
    last_err: Optional[Exception] = None

    for attempt in range(1, max_attempts + 1):
        try:
            r = requests.get(url, headers=headers(cfg), params=params, timeout=60)
            if r.status_code == 204:
                return {}
            if r.status_code in (429, 500, 502, 503, 504):
                retry_after = r.headers.get("Retry-After")
                sleep_s = float(retry_after) if retry_after and retry_after.isdigit() else (0.7 * attempt)
                time.sleep(min(6.0, sleep_s))
                continue

            r.raise_for_status()
            try:
                return r.json()
            except Exception as e:
                snippet = (r.text or "")[:400]
                raise RuntimeError(
                    f"Non-JSON response for GET {path} (status={r.status_code}). First 400 chars: {snippet!r}"
                ) from e
        except Exception as e:
            last_err = e
            time.sleep(0.4 * attempt)

    raise RuntimeError(f"Failed GET {path} after {max_attempts} attempts") from last_err


def find_note_ids(obj: Any) -> Set[int]:
    """
    Extract note ids from events payload.
    We support:
    - {"note": {"id": 123}}
    - {"note_id": 123}
    - {"id": 123} inside a dict keyed by "note"
    """
    out: Set[int] = set()

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            if "note" in x and isinstance(x["note"], dict):
                nid = x["note"].get("id")
                if isinstance(nid, int):
                    out.add(nid)
                elif isinstance(nid, str) and nid.isdigit():
                    out.add(int(nid))
            if "note_id" in x:
                nid2 = x.get("note_id")
                if isinstance(nid2, int):
                    out.add(nid2)
                elif isinstance(nid2, str) and nid2.isdigit():
                    out.add(int(nid2))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for i in x:
                walk(i)

    walk(obj)
    return out


def extract_note_content(note: Dict[str, Any]) -> Dict[str, Any]:
    params = note.get("params") or {}
    return {
        "note_type": note.get("note_type"),
        "params.link": params.get("link"),
        "params.text": params.get("text"),
    }


def text_preview(x: Any, limit: int = 180) -> str:
    if x is None:
        return ""
    s = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
    s = s.replace("\r", " ").replace("\n", " ").strip()
    return s if len(s) <= limit else (s[: limit - 1] + "…")


def load_targets(path: str) -> Tuple[Optional[int], List[str]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    lead_id = raw.get("lead_id")
    if lead_id is not None:
        lead_id = int(lead_id)
    event_ids = [str(x).strip() for x in raw.get("event_ids", []) if str(x).strip()]
    if not event_ids:
        raise RuntimeError(f"{path}: event_ids is empty")
    return lead_id, event_ids


def load_email_filter(path: str) -> str:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    f = raw.get("email_filter") or {}
    mode = (f.get("mode") or "").strip().lower()  # "all" | "only"
    emails = f.get("emails") or []
    if isinstance(emails, str):
        emails = [emails]
    norm = sorted({str(x).strip().lower() for x in emails if str(x).strip()})
    return json.dumps({"mode": mode or "only", "emails": norm}, ensure_ascii=False)


def get_lead_notes(cfg: AmoConfig, lead_id: int, *, limit: int = 250) -> List[Dict[str, Any]]:
    data = get_json(cfg, f"/api/v4/leads/{lead_id}/notes", params={"limit": limit})
    return data.get("_embedded", {}).get("notes", [])


def extract_email_fields(note: Dict[str, Any]) -> Dict[str, Any]:
    params = note.get("params") or {}
    from_email = ((params.get("from") or {}) if isinstance(params.get("from"), dict) else {}).get("email")
    to_email = ((params.get("to") or {}) if isinstance(params.get("to"), dict) else {}).get("email")
    return {
        "mail.thread_id": params.get("thread_id"),
        "mail.message_id": params.get("message_id"),
        "mail.subject": params.get("subject"),
        "mail.from_email": from_email,
        "mail.to_email": to_email,
        "mail.income": params.get("income"),
        "mail.content_summary": params.get("content_summary"),
    }


def try_fetch_mail_message_body(cfg: AmoConfig, message_id: Any) -> str:
    """
    amoMail can store full body separately. Endpoint availability may vary by account.
    We try a couple of common v4 routes; if none works, return empty.
    """
    if message_id is None:
        return ""
    mid = str(message_id).strip()
    if not mid:
        return ""

    candidates = [
        f"/api/v4/mail/messages/{mid}",
        f"/api/v4/mail/messages/{mid}/body",
    ]
    for path in candidates:
        try:
            data = get_json(cfg, path)
        except Exception:
            continue

        # best-effort extraction
        for k in ("text", "body", "content", "html", "plain"):
            v = data.get(k)
            if isinstance(v, str) and v.strip():
                return v
        # sometimes nested
        embedded = data.get("_embedded") or {}
        if isinstance(embedded, dict):
            v2 = embedded.get("body")
            if isinstance(v2, str) and v2.strip():
                return v2
    return ""


def main():
    cfg = load_amo_config()
    lead_id_hint, event_ids = load_targets("config/export_targets.json")
    email_filter_raw = json.loads(load_email_filter("config/export_targets.json"))
    email_mode = (email_filter_raw.get("mode") or "only").lower()
    email_set = set(email_filter_raw.get("emails") or [])

    out_dir = Path("output")
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: List[Dict[str, Any]] = []

    for event_id in event_ids:
        event = get_json(cfg, f"/api/v4/events/{event_id}")
        ev_type = event.get("type")
        ev_created_at = event.get("created_at")
        ev_created_by = event.get("created_by")
        ev_entity_id = event.get("entity_id")
        ev_entity_type = event.get("entity_type")

        lead_id = lead_id_hint or (int(ev_entity_id) if isinstance(ev_entity_id, int) else None)
        note_ids = set()
        note_ids |= find_note_ids(event.get("value_after"))
        note_ids |= find_note_ids(event.get("value_before"))

        if not note_ids:
            rows.append(
                {
                    "event_id": event_id,
                    "event_type": ev_type,
                    "event_created_at": ev_created_at,
                    "event_created_by": ev_created_by,
                    "entity_type": ev_entity_type,
                    "lead_id": lead_id,
                    "note_id": "",
                    "note_type": "",
                    "params.link": "",
                    "params.text_preview": "",
                    "params.text": "",
                    "error": "no note_id in event payload",
                }
            )
            continue

        for note_id in sorted(note_ids):
            note: Dict[str, Any] = {}
            err = ""
            if lead_id is None:
                err = "unknown lead_id for note fetch"
            else:
                try:
                    note = get_json(cfg, f"/api/v4/leads/{lead_id}/notes/{note_id}")
                except Exception as e:
                    err = str(e)

            content = extract_note_content(note) if note else {"note_type": "", "params.link": "", "params.text": ""}
            txt = content.get("params.text") or ""
            rows.append(
                {
                    "event_id": event_id,
                    "event_type": ev_type,
                    "event_created_at": ev_created_at,
                    "event_created_by": ev_created_by,
                    "entity_type": ev_entity_type,
                    "lead_id": lead_id,
                    "note_id": note_id,
                    "note_type": content.get("note_type") or "",
                    "params.link": content.get("params.link") or "",
                    "params.text_preview": text_preview(txt),
                    "params.text": txt,
                    "error": err,
                }
            )

        time.sleep(0.2)

    # Optional: export email thread/message notes for the lead, filtered by email address
    if lead_id_hint is not None and (email_mode == "all" or len(email_set) > 0):
        notes = get_lead_notes(cfg, lead_id_hint, limit=250)
        for n in notes:
            if (n.get("note_type") or "").lower() != "amomail_message":
                continue
            full = get_json(cfg, f"/api/v4/leads/{lead_id_hint}/notes/{int(n['id'])}")
            email_fields = extract_email_fields(full)
            from_email = (email_fields.get("mail.from_email") or "").strip().lower()
            to_email = (email_fields.get("mail.to_email") or "").strip().lower()
            if email_mode != "all":
                if (from_email not in email_set) and (to_email not in email_set):
                    continue

            body = try_fetch_mail_message_body(cfg, email_fields.get("mail.message_id"))
            rows.append(
                {
                    "event_id": "",
                    "event_type": "amomail_message",
                    "event_created_at": full.get("created_at"),
                    "event_created_by": full.get("created_by"),
                    "entity_type": "lead",
                    "lead_id": lead_id_hint,
                    "note_id": full.get("id"),
                    "note_type": full.get("note_type"),
                    "params.link": "",
                    "params.text_preview": text_preview(body or email_fields.get("mail.content_summary") or ""),
                    "params.text": body or "",
                    "error": "",
                    **{k: email_fields.get(k, "") for k in email_fields.keys()},
                }
            )

        time.sleep(0.2)

    (out_dir / "export_by_tids.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    csv_path = out_dir / "export_by_tids.csv"
    fieldnames = [
        "event_id",
        "event_type",
        "event_created_at",
        "event_created_by",
        "entity_type",
        "lead_id",
        "note_id",
        "note_type",
        "params.link",
        "params.text_preview",
        "params.text",
        "error",
        "mail.thread_id",
        "mail.message_id",
        "mail.subject",
        "mail.from_email",
        "mail.to_email",
        "mail.income",
        "mail.content_summary",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fieldnames})

    print(f"Saved {len(rows)} rows to {csv_path}")


if __name__ == "__main__":
    main()

