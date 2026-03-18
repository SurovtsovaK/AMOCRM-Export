## Массовая выгрузка из amoCRM v4 по `pipeline_id` 

### Цель
Выгрузить сделки выбранных воронок и связанные данные:
- **поля сделки**: `pipeline_id`, `status_id`, `responsible_user_id`, кастомные поля
- **notes сделки**: примечания (`common`), звонки (`call_in/call_out`), письма (`amomail_message`)
- **Mango “Текст/Резюме звонка”**: часто лежит **в notes контакта**, а не в notes сделки (тип `extended_service_message`)

Актуальные договорённости по полям:
- из двух полей «Кто обращается» используем **только** поле с `field_id = 719240`;
- поле с `field_id = 580435` («Кто обращается?» в старой формулировке) **не парсим и не выгружаем**.

---

## 1) Получить сделки воронки

Запрос:
- `GET /api/v4/leads?filter[pipeline_id]={PIPELINE_ID}&limit=250&page=1`

Пагинация:
- повторять, пока в ответе есть `_links.next`

Сохранить по сделке минимум:
- `lead.id`
- `lead.name`
- `lead.pipeline_id` **и человекочитаемое название воронки** (по кэшу `/api/v4/leads/pipelines`)
- `lead.status_id` **и человекочитаемое название этапа** (по кэшу `/api/v4/leads/pipelines/{pipeline_id}/statuses`)
- `lead.responsible_user_id` **и человекочитаемое имя пользователя** (по кэшу `/api/v4/users`)
- `lead.created_at`
- `lead.updated_at`
- `lead.loss_reason_id` **и название причины проигрыша** (по кэшу `/api/v4/leads/loss_reasons`)
- `contact_ids` **и имена контактов** (по справочнику `/api/v4/contacts/{id}`)

---

## 2) Для каждой сделки получить связанные контакты

Запрос:
- `GET /api/v4/leads/{lead_id}?with=contacts`

Извлечь:
- `lead._embedded.contacts[].id` → список `contact_id`

Зачем:
- Mango-тексты могут храниться **в ленте контакта**, поэтому `contact_id` нужен обязательно.

---

## 3) Для каждой сделки выгрузить notes сделки

Запрос:
- `GET /api/v4/leads/{lead_id}/notes?limit=250`

### Что парсить

#### Примечания
- **как найти**: `note.note_type == "common"`
- **текст**: `note.params.text`
- **ID**: `note.id`

##### Игнор “шаблонных сценариев диалога”

Есть автогенерируемые примечания-шаблоны (например, `Сценарий диалога на данном этапе сделки: ...`), которые не нужно парсить как “содержательные” комментарии.

Рекомендованный фильтр:
- не включать в выгрузку примечаний те `common`-notes, где:
  - `lower(note.params.text)` содержит `\"сценарий диалога на данном этапе сделки\"`
  - `lower(note.params.text)` содержит `\"название развернутой базы\"` или `\"название развёрнутой базы\"` (учесть обе орфографии)
  - (при необходимости можно добавить сюда другие фиксированные фразы-шаблоны)

Дополнительно игнорируем чисто служебные заметки:
- `note_type == "lead_auto_created"`
- `note_type == "service_message"`

#### Звонки
- **как найти**: `note.note_type in ("call_in", "call_out")`
- **запись** (если есть): `note.params.link`
- **ID**: `note.id`
- **дополнительно сохранять флаги**:
  - `has_recording` — `true/false`, есть ли ссылка на запись;
  - `recording_source` — откуда пришла ссылка: `"lead"` (заметка сделки) или `"contact"` (заметка контакта).

#### Email (amoMail)
- **как найти**: `note.note_type == "amomail_message"`
- **данные** (обычно в `note.params`):
  - **направление**: `income` (true = входящее, false = исходящее)
  - **от кого**: `from.email`, `from.name`
  - **кому**: `to.email`, `to.name`
  - **тема**: `subject`
  - **превью/кусок письма**: `content_summary`
  - **приватность**: `private`
  - **вложения**: `attach_cnt`
  - **статус доставки** (для исходящих): `delivery.status`, `delivery.time`
  - **ID для связывания/догрузки**: `message_id`, `thread_id`

Примечание:
- тело письма может быть доступно отдельным эндпоинтом по `message_id` (зависит от аккаунта/доступов).

---

## 4) Для каждого `contact_id` выгрузить notes контакта (Mango-тексты)

Запрос:
- `GET /api/v4/contacts/{contact_id}/notes?limit=250`

### Mango “Текст/Резюме звонка”

В вашем аккаунте это встречается как:
- `note.note_type == "extended_service_message"`
- **текст**: `note.params.text`

Дополнительная фильтрация (если нужно уменьшить шум):
- `params.text` содержит:
  - `MANGO OFFICE`
  - `Текст звонка`
  - `Резюме звонка`
  - `Исходящий звонок` / `Входящий звонок`

### Чат/бот-диалоги (часто тоже лежат в notes контакта)

В вашем аккаунте встречается сценарий, когда переписка из чата/бота приходит как:
- `event.type = "common_note_added"`
- `event.entity_type = "contact"`
- заметка контакта: `note.note_type == "common"`
- **текст**: `note.params.text`, часто начинается с `visitor:` / `bot:` и содержит диалог

Как парсить при массовой выгрузке:
- `GET /api/v4/contacts/{contact_id}/notes?limit=250`
- фильтр:
  - `note_type == "common"`
  - и (опционально) ключевые слова/префиксы в `params.text`: `visitor:` / `bot:`
- сохранять:
  - `contact_id`, `note_id`, `created_at`
  - `params.text`

#### Фильтрация “это JivoSite”
Если хотите отдельно помечать/отбирать диалоги именно из JivoSite, используйте best-effort фильтр:
- `note_type == "common"` AND (
  - `lower(note.params.text)` содержит `jivo` / `jivosite`
  - **или** (если поле присутствует) `lower(note.params.service)` содержит `jivo` / `jivosite`
)

Рекомендация:
- сохранять признак `source = "jivosite"` (если фильтр сработал), иначе `source = "unknown_chat"`/`"common_note"`.

---

## 5) Как связывать Mango-notes контакта с конкретной сделкой

Базовый вариант (простой и надёжный):
- так как контакт взят из `lead._embedded.contacts`, сохранять Mango-note строкой с колонками:
  - `lead_id`
  - `contact_id`
  - `note_id` (контактной заметки)
  - `note_type`
  - `created_at`
  - `params.text`

Если контакт привязан к нескольким сделкам и вы хотите точнее:
- фильтровать контактные notes по времени:
  - брать только `created_at` в окне около сделки (например, \(lead.created_at - 30d\) … \(lead.updated_at + 30d\))

---

## 6) Рекомендации по производительности
- **Кэшировать** `contacts/{id}/notes`: один контакт может встречаться в нескольких сделках.
- Держать лимиты API (429) → делать retry/backoff.
- Для больших объёмов: сохранять результаты порциями (batch) и продолжать с последней страницы.

---

## 7) Связка задач (`tasks`) и заметок по сделке

Иногда ссылка на карточку сделки содержит `tid`, который на самом деле является **ID задачи**, а не события:

- пример: `.../leads/detail/{lead_id}?t=...&tid=37864588`
- `GET /api/v4/events/37864588` → `204` (нет события)
- `GET /api/v4/tasks/37864588` → `200` (это задача)

### Как получить данные задачи
- `GET /api/v4/tasks/{task_id}`
- важные поля:
  - `entity_type` (для нас важно `\"leads\"`)
  - `entity_id` (это `lead_id`)
  - `created_at`
  - `updated_at`
  - `is_completed` / другие признаки статуса, если нужны

### Как найти заметку, созданную “по задаче” (через события)

1. Получить все события по сделке:
   - `GET /api/v4/events?filter[entity]=leads&filter[entity_id]={lead_id}&order=created_at&limit=250`

2. Отфильтровать события около времени задачи:
   - окно, например: `task.updated_at - Δ` … `task.updated_at + Δ` (5–30 минут в зависимости от сценария)

3. Среди этих событий смотреть:
   - `event.type = "common_note_added"` (и при необходимости другие типы)
   - в `event.value_after[].note.id` лежит `note_id`

4. По каждому `note_id`:
   - `GET /api/v4/leads/{lead_id}/notes/{note_id}`
   - взять текст: `note.params.text`

Таким образом можно связать:
- `task_id` → `lead_id` → `event(s)` → `note_id` → текст примечания, созданного при/после закрытия задачи.


