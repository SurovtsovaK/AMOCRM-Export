import requests
from typing import Dict, List

from src.auth import AmoCRMAuth


TARGET_VALUES = [
    "Предквалифицирован успешно",
    "Купил",
    "Рабочий email (контакт)",
    "Личный email (контакт)",
    "Другой email (контакт)",
    "Рабочий телефон (контакт)",
    "Рабочий прямой телефон (контакт)",
    "Мобильный телефон (контакт)",
    "Домашний телефон (контакт)",
    "Другой телефон (контакт)",
]


def get_headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def fetch_custom_fields(entity: str, domain: str, token: str) -> List[Dict]:
    """
    Универсальная загрузка кастомных полей для сущностей:
    leads / contacts / companies.
    """
    url = f"https://{domain}.amocrm.ru/api/v4/{entity}/custom_fields"
    resp = requests.get(url, headers=get_headers(token))
    resp.raise_for_status()
    return resp.json().get("_embedded", {}).get("custom_fields", [])


def search_in_fields(entity: str, fields: List[Dict]):
    print(f"\n=== Поиск по сущности {entity} ===")
    for field in fields:
        field_id = field.get("id")
        field_name = field.get("name")
        field_code = field.get("code")
        field_type = field.get("type")

        # Сначала проверяем само название поля
        if field_name in TARGET_VALUES:
            print(
                f"[ПОЛЕ] '{field_name}' "
                f"(entity={entity}, field_id={field_id}, code={field_code}, type={field_type})"
            )

        # Затем проверяем перечисления (enums), если есть
        enums = field.get("enums") or field.get("items") or []
        for enum in enums:
            enum_value = enum.get("value")
            if enum_value in TARGET_VALUES:
                print(
                    f"[ЗНАЧЕНИЕ ПОЛЯ] '{enum_value}' "
                    f"(entity={entity}, field_id={field_id}, enum_id={enum.get('id')}, "
                    f"field_name='{field_name}', code={field_code}, type={field_type})"
                )


def main():
    auth = AmoCRMAuth()
    domain = auth.domain
    token = auth.get_access_token()

    # Проверяем в лидах (сделках)
    lead_fields = fetch_custom_fields("leads", domain, token)
    search_in_fields("leads", lead_fields)

    # Проверяем в контактах
    contact_fields = fetch_custom_fields("contacts", domain, token)
    search_in_fields("contacts", contact_fields)

    # Проверяем в компаниях (на всякий случай)
    company_fields = fetch_custom_fields("companies", domain, token)
    search_in_fields("companies", company_fields)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Ошибка при поиске полей: {e}")

