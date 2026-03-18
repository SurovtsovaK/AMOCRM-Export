import requests
from typing import Dict, List

from src.auth import AmoCRMAuth


def get_headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def find_status_ids(domain: str, token: str):
    """
    Ищем статусы сделок с названиями
    'Предквалифицирован успешно' и 'Купил'.
    """
    target_status_names = {"Предквалифицирован успешно", "Купил"}
    url = f"https://{domain}.amocrm.ru/api/v4/leads/pipelines"
    resp = requests.get(url, headers=get_headers(token))
    resp.raise_for_status()

    print("=== Поиск статусов сделок ===")
    data = resp.json()
    pipelines = data.get("_embedded", {}).get("pipelines", [])

    for pipeline in pipelines:
        pipeline_id = pipeline.get("id")
        pipeline_name = pipeline.get("name")

        # В v4 статусы обычно возвращаются в отдельном эндпоинте
        statuses_url = f"https://{domain}.amocrm.ru/api/v4/leads/pipelines/{pipeline_id}/statuses"
        s_resp = requests.get(statuses_url, headers=get_headers(token))
        s_resp.raise_for_status()
        statuses = s_resp.json().get("_embedded", {}).get("statuses", [])

        for status in statuses:
            name = status.get("name")
            if name in target_status_names:
                print(
                    f"Статус '{name}': status_id={status.get('id')}, "
                    f"pipeline_id={pipeline_id}, pipeline_name='{pipeline_name}'"
                )


def find_contact_phone_email_enums(domain: str, token: str):
    """
    Ищем все варианты телефонов и email в контактах (enums поля PHONE/EMAIL).
    """
    url = f"https://{domain}.amocrm.ru/api/v4/contacts/custom_fields"
    resp = requests.get(url, headers=get_headers(token))
    resp.raise_for_status()

    fields = resp.json().get("_embedded", {}).get("custom_fields", [])

    print("\n=== Варианты EMAIL в контактах ===")
    for field in fields:
        if field.get("field_code") == "EMAIL":
            print(
                f"Поле EMAIL: field_id={field.get('id')}, "
                f"name='{field.get('name')}', type={field.get('type')}"
            )
            for enum in field.get("enums", []):
                print(
                    f"  enum_id={enum.get('id')}, value='{enum.get('value')}'"
                )

    print("\n=== Варианты PHONE в контактах ===")
    for field in fields:
        if field.get("field_code") == "PHONE":
            print(
                f"Поле PHONE: field_id={field.get('id')}, "
                f"name='{field.get('name')}', type={field.get('type')}"
            )
            for enum in field.get("enums", []):
                print(
                    f"  enum_id={enum.get('id')}, value='{enum.get('value')}'"
                )


def main():
    auth = AmoCRMAuth()
    domain = auth.domain
    token = auth.get_access_token()

    find_status_ids(domain, token)
    find_contact_phone_email_enums(domain, token)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Ошибка при поиске специальных ID: {e}")

