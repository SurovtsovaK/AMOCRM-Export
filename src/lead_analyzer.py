import requests
import logging
from datetime import datetime
from typing import Dict, List
from ratelimit import limits, sleep_and_retry
import json

logger = logging.getLogger(__name__)

class AmoCRMLeadAnalyzer:
    def __init__(self, auth):
        self.auth = auth
        self.domain = auth.domain
        self.access_token = auth.get_access_token()
        self._cache_pipelines = {}
        self._cache_statuses = {}
        self._load_pipelines_and_statuses()
    
    def _load_pipelines_and_statuses(self):
        """Загружает справочники воронок и статусов"""
        try:
            url = f'https://{self.domain}.amocrm.ru/api/v4/leads/pipelines'
            response = requests.get(url, headers=self._get_headers())
            response.raise_for_status()
            pipelines = response.json().get('_embedded', {}).get('pipelines', [])
            
            logger.debug(f"Загружено воронок: {len(pipelines)}")
            
            for pipeline in pipelines:
                pipeline_id = str(pipeline['id'])
                pipeline_name = pipeline['name']
                self._cache_pipelines[pipeline_id] = pipeline_name
                logger.debug(f"Загружена воронка: {pipeline_id} - {pipeline_name}")
                
                # Получаем статусы для каждой воронки отдельно
                status_url = f'https://{self.domain}.amocrm.ru/api/v4/leads/pipelines/{pipeline_id}/statuses'
                status_response = requests.get(status_url, headers=self._get_headers())
                status_response.raise_for_status()
                
                statuses = status_response.json().get('_embedded', {}).get('statuses', [])
                logger.debug(f"Загружено статусов для воронки {pipeline_name}: {len(statuses)}")
                
                for status in statuses:
                    status_id = str(status['id'])
                    status_name = status['name']
                    self._cache_statuses[status_id] = {
                        'name': status_name,
                        'pipeline_id': pipeline_id,
                        'pipeline_name': pipeline_name
                    }
                    logger.debug(f"Загружен статус: {status_id} - {status_name} (воронка: {pipeline_name})")
                    
            logger.debug(f"Всего загружено статусов: {len(self._cache_statuses)}")
            logger.debug(f"Кэш статусов: {json.dumps(self._cache_statuses, indent=2, ensure_ascii=False)}")
            logger.debug(f"Кэш воронок: {json.dumps(self._cache_pipelines, indent=2, ensure_ascii=False)}")
            
        except Exception as e:
            logger.error(f"Ошибка при загрузке справочников: {str(e)}")
            raise

    def _get_status_info(self, status_id: str, pipeline_id: str = None) -> str:
        """Получает информацию о статусе с учетом воронки"""
        logger.debug(f"Получение информации о статусе: status_id={status_id}, pipeline_id={pipeline_id}")
        
        if not status_id:
            logger.debug("Пустой status_id")
            return 'Неизвестный статус'
            
        # Если статус передан в формате словаря
        if isinstance(status_id, dict):
            try:
                # Извлекаем ID статуса из структуры
                lead_status = status_id.get('lead_status', {})
                status_id = str(lead_status.get('id'))
                pipeline_id = str(lead_status.get('pipeline_id'))
                logger.debug(f"Извлечены данные из словаря: status_id={status_id}, pipeline_id={pipeline_id}")
            except Exception as e:
                logger.error(f"Ошибка при извлечении данных из словаря: {str(e)}")
                return 'Некорректный формат статуса'
        
        # Приводим к строке для поиска в кеше
        status_id = str(status_id)
        if status_id == 'None':
            logger.debug("status_id == 'None'")
            return 'Неизвестный статус'
            
        status = self._cache_statuses.get(status_id)
        logger.debug(f"Найден статус в кэше: {status}")
        
        if not status:
            logger.debug(f"Статус {status_id} не найден в кэше")
            return f'Статус {status_id}'
            
        if pipeline_id and status['pipeline_id'] != str(pipeline_id):
            result = f'{status["name"]} (в воронке {status["pipeline_name"]})'
            logger.debug(f"Возвращаем статус с указанием воронки: {result}")
            return result
            
        logger.debug(f"Возвращаем название статуса: {status['name']}")
        return status['name']

    @sleep_and_retry
    @limits(calls=5, period=1)
    def _get_lead_details(self, lead_id: int) -> Dict:
        url = f'https://{self.domain}.amocrm.ru/api/v4/leads/{lead_id}'
        response = requests.get(url, headers=self._get_headers())
        response.raise_for_status()
        return response.json()

    @sleep_and_retry
    @limits(calls=5, period=1)
    def _get_lead_events(self, lead_id: int) -> List[Dict]:
        url = f'https://{self.domain}.amocrm.ru/api/v4/events'
        params = {
            'filter[entity]': 'leads',
            'filter[entity_id]': lead_id,
            'order': 'created_at'
        }
        response = requests.get(url, headers=self._get_headers(), params=params)
        response.raise_for_status()
        return response.json().get('_embedded', {}).get('events', [])

    @sleep_and_retry
    @limits(calls=5, period=1)
    def _get_contact_info(self, contact_id: int) -> Dict:
        """Получает информацию о контакте"""
        url = f'https://{self.domain}.amocrm.ru/api/v4/contacts/{contact_id}'
        response = requests.get(url, headers=self._get_headers())
        response.raise_for_status()
        return response.json()

    def _extract_phone_from_contact(self, contact_data: Dict) -> str:
        """Извлекает номер телефона из данных контакта"""
        try:
            custom_fields = contact_data.get('custom_fields_values', [])
            for field in custom_fields:
                if field.get('field_type') == 'multitext' and field.get('field_code') == 'PHONE':
                    values = field.get('values', [])
                    if values:
                        return values[0].get('value', 'Не указан')
            return 'Не указан'
        except Exception as e:
            logger.error(f"Ошибка при извлечении телефона: {str(e)}")
            return 'Ошибка получения'

    def _get_lead_contacts(self, lead_id: int) -> List[Dict]:
        """Получает список контактов, связанных со сделкой"""
        try:
            # Получаем сделку с встроенными контактами
            url = f'https://{self.domain}.amocrm.ru/api/v4/leads/{lead_id}'
            params = {'with': 'contacts'}
            response = requests.get(url, headers=self._get_headers(), params=params)
            response.raise_for_status()
            lead_data = response.json()
            
            contacts_info = []
            embedded = lead_data.get('_embedded', {})
            contacts = embedded.get('contacts', [])
            
            for contact in contacts:
                contact_id = contact.get('id')
                if contact_id:
                    # Получаем полную информацию о контакте
                    contact_full = self._get_contact_info(contact_id)
                    phone = self._extract_phone_from_contact(contact_full)
                    contacts_info.append({
                        'id': contact_id,
                        'name': contact_full.get('name', 'Без имени'),
                        'phone': phone
                    })
            
            return contacts_info
        except Exception as e:
            logger.error(f"Ошибка при получении контактов сделки: {str(e)}")
            return []

    def get_lead_info(self, lead_id: int) -> Dict:
        try:
            basic_info = self._get_lead_details(lead_id)
            events = self._get_lead_events(lead_id)
            current_pipeline_id = str(basic_info.get('pipeline_id'))
            contacts = self._get_lead_contacts(lead_id)
            
            movement_history = self._analyze_movement(events, current_pipeline_id)
            
            return {
                'basic_info': basic_info,
                'movement': movement_history,
                'pipeline_name': self._cache_pipelines.get(current_pipeline_id, 'Неизвестная воронка'),
                'status_name': self._get_status_info(str(basic_info.get('status_id')), current_pipeline_id),
                'contacts': contacts
            }
        except Exception as e:
            logger.error(f"Ошибка при получении информации о сделке: {str(e)}")
            raise

    def _analyze_movement(self, events: List[Dict], current_pipeline_id: str) -> List[Dict]:
        """Анализирует историю движения сделки"""
        movement = []
        for event in events:
            if event['type'] in ['lead_status_changed', 'lead_pipeline_changed']:
                event_info = {
                    'timestamp': datetime.fromtimestamp(event['created_at']),
                    'type': event['type']
                }
                
                try:
                    # Извлекаем данные о статусе и воронке
                    before_data = event.get('value_before', [{}])[0].get('lead_status', {})
                    after_data = event.get('value_after', [{}])[0].get('lead_status', {})
                    
                    # Получаем названия воронок и статусов
                    before_pipeline_id = str(before_data.get('pipeline_id', ''))
                    after_pipeline_id = str(after_data.get('pipeline_id', ''))
                    before_status_id = str(before_data.get('id', ''))
                    after_status_id = str(after_data.get('id', ''))
                    
                    before_pipeline_name = self._cache_pipelines.get(before_pipeline_id, 'Неизвестная воронка')
                    after_pipeline_name = self._cache_pipelines.get(after_pipeline_id, 'Неизвестная воронка')
                    before_status_name = self._get_status_info(before_status_id, before_pipeline_id)
                    after_status_name = self._get_status_info(after_status_id, after_pipeline_id)
                    
                    # Формируем строки для вывода
                    event_info.update({
                        'from': f"{before_pipeline_name} → {before_status_name}",
                        'to': f"{after_pipeline_name} → {after_status_name}"
                    })
                    
                except Exception as e:
                    logger.error(f"Ошибка при анализе события {event['type']}: {str(e)}")
                    event_info.update({
                        'from': 'Ошибка анализа',
                        'to': 'Ошибка анализа'
                    })
                
                movement.append(event_info)
        
        return movement

    def _get_headers(self) -> Dict:
        return {
            'Authorization': f'Bearer {self.access_token}',
            'Content-Type': 'application/json'
        } 