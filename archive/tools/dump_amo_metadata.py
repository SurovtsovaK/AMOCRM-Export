import json
import requests
from pathlib import Path

from src.auth import AmoCRMAuth


def get_headers(token: str):
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def main():
    base_dir = Path(__file__).resolve().parent

    auth = AmoCRMAuth()
    domain = auth.domain
    token = auth.get_access_token()
    headers = get_headers(token)

    # 1) Воронки + статусы
    print("Запрашиваем /leads/pipelines ...")
    pipelines_url = f"https://{domain}.amocrm.ru/api/v4/leads/pipelines"
    p_resp = requests.get(pipelines_url, headers=headers)
    p_resp.raise_for_status()
    pipelines_data = p_resp.json()

    # Для каждой воронки отдельно заберем статусы и положим в структуру
    for pipeline in pipelines_data.get("_embedded", {}).get("pipelines", []):
        pid = pipeline.get("id")
        statuses_url = f"https://{domain}.amocrm.ru/api/v4/leads/pipelines/{pid}/statuses"
        s_resp = requests.get(statuses_url, headers=headers)
        s_resp.raise_for_status()
        pipeline["__statuses"] = s_resp.json()

    (base_dir / "amo_pipelines_statuses_dump.json").write_text(
        json.dumps(pipelines_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("Сохранили amo_pipelines_statuses_dump.json")

    # 2) Кастомные поля контактов
    print("Запрашиваем /contacts/custom_fields ...")
    c_cf_url = f"https://{domain}.amocrm.ru/api/v4/contacts/custom_fields"
    c_cf_resp = requests.get(c_cf_url, headers=headers)
    c_cf_resp.raise_for_status()
    c_cf_data = c_cf_resp.json()

    (base_dir / "amo_contacts_custom_fields_dump.json").write_text(
        json.dumps(c_cf_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("Сохранили amo_contacts_custom_fields_dump.json")

    # 3) Попытка вытащить метаданные аккаунта, включая поля
    print("Запрашиваем /account с with=... (может вернуть 400, это нормально)")
    acc_url = (
        f"https://{domain}.amocrm.ru/api/v4/account"
        f"?with=custom_fields,leads_statuses,pipelines,leads,contacts"
    )
    acc_resp = requests.get(acc_url, headers=headers)
    try:
        acc_resp.raise_for_status()
        acc_data = acc_resp.json()
    except Exception as e:
        acc_data = {"error": str(e), "status_code": acc_resp.status_code, "body": acc_resp.text}

    (base_dir / "amo_account_dump.json").write_text(
        json.dumps(acc_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("Сохранили amo_account_dump.json")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Ошибка при дампе метаданных: {e}")

