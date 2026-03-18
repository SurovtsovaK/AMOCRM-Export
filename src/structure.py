import os
import pandas as pd
import requests
from datetime import datetime
from typing import Dict, List
from src.auth import AmoCRMAuth
from ratelimit import limits, sleep_and_retry
from src.utils import get_output_filename

class AmoCRMStructure:
    def __init__(self, auth: AmoCRMAuth):
        self.auth = auth
        self.domain = auth.domain
        
    def analyze_structure(self) -> str:
        """Анализирует структуру AmoCRM и возвращает путь к файлу с результатами"""
        try:
            # Получаем токен
            access_token = self.auth.get_access_token()
            
            # Получаем данные
            pipelines = self._get_pipelines(access_token)
            
            # Сохраняем результаты
            filename = get_output_filename('amo_structure')
            df = pd.DataFrame(pipelines)
            df.to_excel(filename, index=False)
            
            return filename
            
        except Exception as e:
            print(f"Ошибка при анализе структуры: {str(e)}")
            raise

    @sleep_and_retry
    @limits(calls=5, period=1)
    def _get_pipelines(self, access_token: str) -> List[Dict]:
        """Получает список воронок"""
        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json'
        }
        
        url = f'https://{self.domain}.amocrm.ru/api/v4/leads/pipelines'
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        
        return response.json()['_embedded']['pipelines']
