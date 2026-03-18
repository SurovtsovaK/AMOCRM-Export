import requests
import pandas as pd
from typing import List, Dict

from src.auth import AmoCRMAuth
from src.utils import get_output_filename


def get_headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def fetch_lead_custom_fields(domain: str, token: str) -> List[Dict]:
    """
    Возвращает список всех пользовательских полей сделок из AmoCRM.
    """
    url = f"https://{domain}.amocrm.ru/api/v4/leads/custom_fields"
    response = requests.get(url, headers=get_headers(token))
    response.raise_for_status()

    data = response.json()
    return data.get("_embedded", {}).get("custom_fields", [])


def export_deal_fields() -> str:
    """
    Получает из AmoCRM все поля сделок и сохраняет их в Excel.

    Возвращает путь к созданному файлу.
    """
    auth = AmoCRMAuth()
    domain = auth.domain
    access_token = auth.get_access_token()

    if not access_token:
        raise RuntimeError(
            "Access token не найден. Сначала выполните авторизацию в приложении,"
            " чтобы в файле tokens.json появился действующий токен."
        )

    custom_fields = fetch_lead_custom_fields(domain, access_token)

    # Преобразуем в удобный для анализа вид
    rows = []
    for field in custom_fields:
        rows.append(
            {
                "id": field.get("id"),
                "name": field.get("name"),
                "code": field.get("code"),
                "type": field.get("type"),
                "sort": field.get("sort"),
                "is_required": field.get("is_required"),
                "is_deletable": field.get("is_deletable"),
            }
        )

    if not rows:
        raise RuntimeError("Не удалось получить ни одного пользовательского поля сделок.")

    filename = get_output_filename("amo_deal_fields")
    df = pd.DataFrame(rows)
    df.to_excel(filename, index=False)

    return filename


if __name__ == "__main__":
    try:
        output_file = export_deal_fields()
        print(f"Поля сделок выгружены в файл: {output_file}")
    except Exception as e:
        print(f"Ошибка при выгрузке полей сделок: {e}")

