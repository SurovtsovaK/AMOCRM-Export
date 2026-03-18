import requests
import json
from datetime import datetime
from typing import Dict
import os
from config.settings import AMO_DOMAIN, AMO_CLIENT_ID, AMO_CLIENT_SECRET, AMO_REDIRECT_URI

class AmoCRMAuth:
    def __init__(self):
        self.domain = "cleverence"
        self.tokens_file = "tokens.json"
        self._load_tokens()
        self.client_id = AMO_CLIENT_ID
        self.client_secret = AMO_CLIENT_SECRET
        self.redirect_uri = AMO_REDIRECT_URI
        self.access_token = None
        self.refresh_token = None

    def authorize(self, auth_code: str):
        """Авторизация по коду"""
        self.auth_code = auth_code
        self._get_tokens()
        
    def _load_tokens(self):
        """Загружает токены из файла"""
        try:
            with open(self.tokens_file, 'r') as f:
                self.tokens = json.load(f)
        except:
            self.tokens = {}
            
    def _save_tokens(self):
        """Сохраняет токены в файл"""
        with open(self.tokens_file, 'w') as f:
            json.dump(self.tokens, f)
            
    def get_access_token(self) -> str:
        """Возвращает действующий access token, при необходимости обновляя его по refresh_token."""
        # Если токен отсутствует – просим сначала авторизоваться
        if not self.tokens.get('access_token'):
            raise RuntimeError(
                "Access token не найден. Сначала выполните авторизацию по коду, "
                "чтобы в tokens.json появились токены."
            )

        # Если есть информация о времени жизни токена – проверяем, не истек ли он
        try:
            if self._is_token_expired(self.tokens):
                refresh_token = self.tokens.get('refresh_token')
                if not refresh_token:
                    raise RuntimeError(
                        "Refresh token не найден. Повторите авторизацию по коду."
                    )
                return self._refresh_token(refresh_token)
        except Exception:
            # В случае любой ошибки при проверке/обновлении вернем текущий токен как есть
            return self.tokens.get('access_token', '')

        return self.tokens.get('access_token', '')

    def _get_tokens(self):
        """Получение токенов"""
        url = f'https://{self.domain}.amocrm.ru/oauth2/access_token'
        data = {
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'grant_type': 'authorization_code',
            'code': self.auth_code,
            'redirect_uri': self.redirect_uri
        }
        
        try:
            response = requests.post(url, json=data)
            response.raise_for_status()
            auth_data = response.json()

            self.access_token = auth_data['access_token']
            self.refresh_token = auth_data['refresh_token']

            # Сохраняем полную информацию о токене, включая срок жизни
            self.tokens['access_token'] = self.access_token
            self.tokens['refresh_token'] = self.refresh_token
            self.tokens['created_at'] = auth_data.get('created_at')
            self.tokens['expires_in'] = auth_data.get('expires_in')
            self._save_tokens()
            print("Авторизация успешна! Токены сохранены.")
            
        except requests.exceptions.RequestException as e:
            print(f"Ошибка при авторизации: {e}")
            raise

    def _refresh_token(self, refresh_token: str) -> str:
        """Обновление токена"""
        url = f'https://{self.domain}.amocrm.ru/oauth2/access_token'
        data = {
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'grant_type': 'refresh_token',
            'refresh_token': refresh_token,
            'redirect_uri': self.redirect_uri
        }
        
        try:
            response = requests.post(url, json=data)
            response.raise_for_status()
            auth_data = response.json()

            self.access_token = auth_data['access_token']
            self.refresh_token = auth_data['refresh_token']

            # Обновляем сохраненные токены и метаданные
            self.tokens['access_token'] = self.access_token
            self.tokens['refresh_token'] = self.refresh_token
            self.tokens['created_at'] = auth_data.get('created_at')
            self.tokens['expires_in'] = auth_data.get('expires_in')
            self._save_tokens()
            return self.access_token
            
        except requests.exceptions.RequestException as e:
            print(f"Ошибка при обновлении токена: {e}")
            raise

    def _is_token_expired(self, tokens: Dict) -> bool:
        """Проверка, истек ли токен"""
        created_at = tokens.get('created_at', 0)
        expires_in = tokens.get('expires_in', 0)
        return (datetime.now().timestamp() - created_at) > expires_in 
    
    