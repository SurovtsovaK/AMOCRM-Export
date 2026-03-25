import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import pandas as pd
import requests


@dataclass(frozen=True)
class AmoConfig:
    domain: str
    access_token: str


TARGET_PIPELINES = [
    "Предквалификация",
    "Потенциальный пользователь",
    "Действующий пользователь",
    "Подписка на обновления",
    "Потенциальный партнер",
    "Действующий партнер",
]

LEAD_CUSTOM_FIELDS = {
    "Какая в целом стоит задача?": 719322,
    "Квалификация ЗАДАЧИ": 719320,
    "Кто обращается": 719240,
    "Почему закрыли сделку?": 703756,
    "Продукт/услуга": 712434,
    "Канал обращения": 578803,
    "Источник узнавания": 586723,
    "Источник лида": 578821,
    "Цель обращения": 704952,
}

CONTACT_CUSTOM_FIELDS = {
    "Учетная система": 715302,
    "Тип бизнеса": 717874,
    "Должность клиента": 38067,
    "Продукт Клеверенс": 721692,
}


def load_config(tokens_path: str = "tokens.json", domain: str = "cleverence") -> AmoConfig:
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
            return r.json()
        except Exception as e:
            last_err = e
            time.sleep(0.4 * attempt)
    raise RuntimeError(f"Failed GET {path} after {max_attempts} attempts") from last_err


def iter_pipelines(cfg: AmoConfig) -> Iterable[Dict[str, Any]]:
    data = get_json(cfg, "/api/v4/leads/pipelines", params={"limit": 250})
    yield from data.get("_embedded", {}).get("pipelines", [])


def find_pipeline_ids(cfg: AmoConfig, names: List[str]) -> Dict[str, int]:
    """Резолвит список названий воронок в {name -> pipeline_id} за один запрос."""
    targets = {n.strip().lower(): n for n in names}
    result: Dict[str, int] = {}
    for p in iter_pipelines(cfg):
        pid = p.get("id")
        pname = (p.get("name") or "").strip()
        if not isinstance(pid, int) or not pname:
            continue
        key = pname.lower()
        if key in targets:
            result[targets[key]] = pid
    missing = set(names) - set(result)
    if missing:
        raise RuntimeError(f"Воронки не найдены: {missing}")
    return result


def get_leads_by_pipeline(cfg: AmoConfig, pipeline_id: int, limit: int = 5, offset: int = 0) -> List[Dict[str, Any]]:
    data = get_json(
        cfg,
        "/api/v4/leads",
        params={
            "filter[pipeline_id]": pipeline_id,
            "limit": 250,
            "order[updated_at]": "desc",
            "page": 1,
        },
    )
    leads = data.get("_embedded", {}).get("leads", [])
    if offset:
        leads = leads[offset:]
    return leads[:limit]


def get_lead_with_contacts(cfg: AmoConfig, lead_id: int) -> Dict[str, Any]:
    return get_json(cfg, f"/api/v4/leads/{lead_id}", params={"with": "contacts"})


def get_lead_notes(cfg: AmoConfig, lead_id: int) -> List[Dict[str, Any]]:
    data = get_json(cfg, f"/api/v4/leads/{lead_id}/notes", params={"limit": 250})
    return data.get("_embedded", {}).get("notes", [])


def get_contact_notes(cfg: AmoConfig, contact_id: int) -> List[Dict[str, Any]]:
    data = get_json(cfg, f"/api/v4/contacts/{contact_id}/notes", params={"limit": 250})
    return data.get("_embedded", {}).get("notes", [])


def load_loss_reasons_map(cfg: AmoConfig) -> Dict[int, str]:
    """
    Карта причин проигрыша: {loss_reason_id -> name}
    """
    reasons: Dict[int, str] = {}
    data = get_json(cfg, "/api/v4/leads/loss_reasons", params={"limit": 250})
    for r in data.get("_embedded", {}).get("loss_reasons", []):
        rid = r.get("id")
        name = r.get("name")
        if isinstance(rid, int) and isinstance(name, str):
            reasons[rid] = name
    return reasons


def get_contact_name(cfg: AmoConfig, contact_id: int, cache: Dict[int, str]) -> str:
    """
    Возвращает имя контакта по id с кэшированием.
    """
    if contact_id in cache:
        return cache[contact_id]
    data = get_json(cfg, f"/api/v4/contacts/{contact_id}")
    name = str(data.get("name") or "")
    cache[contact_id] = name
    return name


def get_contact_data(cfg: AmoConfig, contact_id: int, cache: Dict[int, Dict[str, Any]]) -> Dict[str, Any]:
    """Возвращает полные данные контакта по id с кэшированием."""
    if contact_id in cache:
        return cache[contact_id]
    data = get_json(cfg, f"/api/v4/contacts/{contact_id}")
    cache[contact_id] = data
    return data


def load_pipeline_and_status_maps(cfg: AmoConfig) -> Tuple[Dict[int, str], Dict[int, str]]:
    """
    Возвращает:
    - pipelines: {pipeline_id -> pipeline_name}
    - statuses: {status_id -> status_name}
    """
    pipelines: Dict[int, str] = {}
    statuses: Dict[int, str] = {}
    for p in iter_pipelines(cfg):
        pid = p.get("id")
        name = p.get("name")
        if isinstance(pid, int) and isinstance(name, str):
            pipelines[pid] = name
            # статусы для каждой воронки
            st_data = get_json(cfg, f"/api/v4/leads/pipelines/{pid}/statuses", params={"limit": 250})
            for st in st_data.get("_embedded", {}).get("statuses", []):
                sid = st.get("id")
                sname = st.get("name")
                if isinstance(sid, int) and isinstance(sname, str):
                    statuses[sid] = sname
    return pipelines, statuses


def load_users_map(cfg: AmoConfig) -> Dict[int, str]:
    """
    Карта пользователей: {user_id -> user_name}
    """
    users: Dict[int, str] = {}
    page = 1
    while True:
        data = get_json(cfg, "/api/v4/users", params={"limit": 250, "page": page})
        arr = data.get("_embedded", {}).get("users", [])
        if not arr:
            break
        for u in arr:
            uid = u.get("id")
            name = u.get("name")
            if isinstance(uid, int) and isinstance(name, str):
                users[uid] = name
        if not data.get("_links", {}).get("next"):
            break
        page += 1
    return users


def extract_custom_field_value(lead: Dict[str, Any], field_id: int) -> str:
    for f in lead.get("custom_fields_values", []) or []:
        if f.get("field_id") != field_id:
            continue
        values = f.get("values") or []
        if not values:
            return ""
        v0 = values[0]
        # prefer explicit value/text
        if isinstance(v0, dict):
            if "value" in v0 and v0["value"] is not None:
                return str(v0["value"])
            if "text" in v0 and v0["text"] is not None:
                return str(v0["text"])
            if "enum_id" in v0 and v0["enum_id"] is not None:
                return str(v0["enum_id"])
        return str(v0)
    return ""


def extract_contact_custom_field_values(
    cfg: AmoConfig,
    contact_ids: List[int],
    field_id: int,
    contact_cache: Dict[int, Dict[str, Any]],
) -> str:
    """
    Собирает значения кастомного поля по всем контактам сделки.
    Возвращает уникальные непустые значения через '; '.
    """
    values: List[str] = []
    seen = set()
    for cid in contact_ids:
        cdata = get_contact_data(cfg, cid, contact_cache)
        raw = extract_custom_field_value(cdata, field_id).strip()
        if not raw or raw in seen:
            continue
        seen.add(raw)
        values.append(raw)
    return "; ".join(values)


def is_mango_text_note(note: Dict[str, Any]) -> bool:
    if (note.get("note_type") or "").lower() == "extended_service_message":
        return True
    params = note.get("params") or {}
    raw = params.get("text") or ""
    if isinstance(raw, list):
        txt = " ".join(str(x) for x in raw)
    else:
        txt = str(raw)
    t = txt.lower()
    return ("mango office" in t) or ("текст звонка" in t) or ("резюме звонка" in t)


def is_jivo_note(note: Dict[str, Any]) -> bool:
    params = note.get("params") or {}
    raw = params.get("text") or ""
    if isinstance(raw, list):
        txt = " ".join(str(x) for x in raw)
    else:
        txt = str(raw)
    svc = params.get("service") or ""
    t = (txt or "").lower()
    s = (svc or "").lower()
    return ("jivo" in t) or ("jivosite" in t) or ("jivo" in s) or ("jivosite" in s)


def shorten(s: str, n: int = 240) -> str:
    if isinstance(s, list):
        base = " ".join(str(x) for x in s)
    else:
        base = str(s or "")
    s2 = base.replace("\r", " ").replace("\n", " ").strip()
    return s2 if len(s2) <= n else (s2[: n - 1] + "…")


def is_template_common_note(note: Dict[str, Any]) -> bool:
    """
    Игнорируем автогенерируемые сценарии диалога, вроде:
    'Сценарий диалога на данном этапе сделки: ...'
    При необходимости сюда можно добавлять другие фиксированные шаблоны.
    """
    if (note.get("note_type") or "").lower() != "common":
        return False
    params = note.get("params") or {}
    txt = (params.get("text") or "")
    t = str(txt).lower()
    if "сценарий диалога на данном этапе сделки" in t:
        return True
    # обе орфографии: с ё и без
    if "название развернутой базы" in t or "название развёрнутой базы" in t or "название развернутои базы" in t:
        return True
    return False


def main():
    cfg = load_config()
    pipeline_ids = find_pipeline_ids(cfg, TARGET_PIPELINES)
    print(f"Целевые воронки: { {n: pid for n, pid in pipeline_ids.items()} }")

    pipelines_map, statuses_map = load_pipeline_and_status_maps(cfg)
    users_map = load_users_map(cfg)
    loss_reasons_map = load_loss_reasons_map(cfg)
    contact_name_cache: Dict[int, str] = {}
    contact_data_cache: Dict[int, Dict[str, Any]] = {}

    leads_rows: List[Dict[str, Any]] = []
    lead_notes_rows: List[Dict[str, Any]] = []
    contact_notes_rows: List[Dict[str, Any]] = []

    for pipeline_name, pipeline_id in pipeline_ids.items():
        leads_short = get_leads_by_pipeline(cfg, pipeline_id, limit=5)
        print(f"  [{pipeline_name}] (id={pipeline_id}): получено {len(leads_short)} сделок")

        for lead in leads_short:
            lead_id = int(lead["id"])
            full = get_lead_with_contacts(cfg, lead_id)
            contact_ids = [int(c.get("id")) for c in (full.get("_embedded", {}).get("contacts", []) or []) if c.get("id")]
            contact_names = [get_contact_name(cfg, cid, contact_name_cache) for cid in contact_ids] if contact_ids else []

            row = {
                "lead_id": lead_id,
                "lead_name": full.get("name"),
                "deal_amount": full.get("price"),
                "pipeline_id": full.get("pipeline_id"),
                "pipeline_name": pipelines_map.get(full.get("pipeline_id") or 0, ""),
                "status_id": full.get("status_id"),
                "status_name": statuses_map.get(full.get("status_id") or 0, ""),
                "responsible_user_id": full.get("responsible_user_id"),
                "responsible_user_name": users_map.get(full.get("responsible_user_id") or 0, ""),
                "created_at": full.get("created_at"),
                "updated_at": full.get("updated_at"),
                "loss_reason_id": full.get("loss_reason_id"),
                "loss_reason_name": loss_reasons_map.get(full.get("loss_reason_id") or 0, ""),
                "contact_ids": ",".join(str(x) for x in contact_ids),
                "contact_names": ",".join(contact_names),
            }
            for label, fid in LEAD_CUSTOM_FIELDS.items():
                row[f"cf:{label}({fid})"] = extract_custom_field_value(full, fid)
            for label, fid in CONTACT_CUSTOM_FIELDS.items():
                row[f"contact_cf:{label}({fid})"] = extract_contact_custom_field_values(
                    cfg,
                    contact_ids,
                    fid,
                    contact_data_cache,
                )

            leads_rows.append(row)

            notes = get_lead_notes(cfg, lead_id)
            for n in notes:
                ntype = (n.get("note_type") or "").lower()
                if ntype in ("lead_auto_created", "service_message"):
                    continue
                if is_template_common_note(n):
                    continue
                params = n.get("params") or {}
                lead_notes_rows.append(
                    {
                        "lead_id": lead_id,
                        "note_id": n.get("id"),
                        "note_type": n.get("note_type"),
                        "created_at": n.get("created_at"),
                        "created_by": n.get("created_by"),
                        "responsible_user_id": n.get("responsible_user_id"),
                        "params.link": params.get("link"),
                        "has_recording": bool(params.get("link")) if ntype in ("call_in", "call_out") else False,
                        "recording_source": "lead" if (ntype in ("call_in", "call_out") and params.get("link")) else "",
                        "params.text_preview": shorten(params.get("text") or ""),
                        "is_transcript_like": (
                            (n.get("note_type") or "").lower() == "common"
                            and any(
                                k in (params.get("text") or "").lower()
                                for k in ["расшифров", "результат анализа", "текст звонка", "резюме звонка"]
                            )
                        ),
                        "is_email": (n.get("note_type") or "").lower() == "amomail_message",
                    }
                )

            for cid in contact_ids:
                cnotes = get_contact_notes(cfg, int(cid))
                for cn in cnotes:
                    params = cn.get("params") or {}
                    txt = params.get("text") or ""
                    contact_notes_rows.append(
                        {
                            "lead_id": lead_id,
                            "contact_id": int(cid),
                            "note_id": cn.get("id"),
                            "note_type": cn.get("note_type"),
                            "created_at": cn.get("created_at"),
                            "created_by": cn.get("created_by"),
                            "responsible_user_id": cn.get("responsible_user_id"),
                            "source_guess": (
                                "mango_text"
                                if is_mango_text_note(cn)
                                else ("jivosite" if is_jivo_note(cn) else "")
                            ),
                            "has_recording": bool(params.get("link")),
                            "recording_source": "contact" if params.get("link") else "",
                            "params.text_preview": shorten(txt),
                        }
                    )

            time.sleep(0.2)

    out_dir = Path("output")
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / "pipeline_leads_export.xlsx"

    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        pd.DataFrame(leads_rows).to_excel(writer, index=False, sheet_name="leads")
        pd.DataFrame(lead_notes_rows).to_excel(writer, index=False, sheet_name="lead_notes")
        pd.DataFrame(contact_notes_rows).to_excel(writer, index=False, sheet_name="contact_notes")

    print(f"Saved: {out_path}")


if __name__ == "__main__":
    main()

