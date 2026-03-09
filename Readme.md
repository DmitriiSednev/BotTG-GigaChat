## GigaChat Telegram бот

### Зависимости

```bash
pip install -r requirements.txt
```

В `requirements.txt`:

- `pyTelegramBotAPI`
- `requests`
- `python-dotenv` (опционально, но удобно для работы с `.env`)

### Настройка `.env`

Создай файл `.env` (можно взять за основу `.env.example`) рядом с `bot.py`:

```env
BOT_TOKEN="1234567890:YOUR_TELEGRAM_BOT_TOKEN"
GIGACHAT_AUTH="BASE64_GIGACHAT_AUTH_STRING"
```

- переменные читаются так:

```python
GIGACHAT_AUTH = os.getenv("GIGACHAT_AUTH")
BOT_TOKEN = os.getenv("BOT_TOKEN")
```

### Память и режимы

- Память по чатам хранится в оперативке в словарях `chat_histories` и `chat_modes` внутри `bot.py`.
- Для каждого `chat_id` сохраняется история сообщений в формате, совместимом с GigaChat (`role` + `content`).
- В запрос уходит только хвост истории (последние ~20 сообщений), чтобы не раздувать контекст.
- После перезапуска процесса память обнуляется (но диалоги остаются в лог-файле, см. ниже).

Доступные режимы (меняются командами):

- `/mode_short` — короткие ответы;
- `/mode_long` — длинные, более подробные ответы;
- `/mode_creative` — креативные ответы с повышенной температурой;
- `/mode_teacher` — режим «Учитель английского» (ответ на английском, правки, короткие пояснения по-русски).

Режим влияет на `temperature`, `max_tokens` и системный промпт, который идёт в начало истории.

### Логирование диалогов

- Логи пишутся в файл `chat_logs.jsonl` рядом с `bot.py`.
- Формат — по одной JSON‑строке на событие:

```json
{"ts": "...", "chat_id": 123, "role": "user", "event": "message", "mode": "short", "text": "привет"}
{"ts": "...", "chat_id": 123, "role": "assistant", "event": "message", "mode": "short", "text": "Ответ бота"}
{"ts": "...", "chat_id": 123, "role": "system", "event": "mode_change", "mode": "teacher", "text": "/mode_teacher"}
```

Логируются:

- запуск (`/start`);
- смена режима (`/mode_*`);
- каждое входящее сообщение пользователя;
- каждый ответ ассистента.

### Запуск бота

```bash
python bot.py
```

Бот запускается в режиме `polling` и обслуживает несколько чатов одновременно, сохраняя для каждого отдельную историю и режим.
   