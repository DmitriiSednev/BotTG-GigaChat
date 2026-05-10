import asyncio
import json
import os
import uuid
from datetime import datetime
from pathlib import Path

import aiohttp
import requests
from telebot import types
from telebot.async_telebot import AsyncTeleBot

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

GIGACHAT_AUTH = os.getenv("GIGACHAT_AUTH")
GIGACHAT_SCOPE = os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
GIGACHAT_API_URL = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"
GIGACHAT_TOKEN_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
GIGACHAT_MODEL = os.getenv("GIGACHAT_MODEL", "GigaChat-2-Max")

BOT_TOKEN = os.getenv("BOT_TOKEN")
bot = AsyncTeleBot(BOT_TOKEN)

# Whitelist: ALLOWED_CHAT_IDS=id1,id2 в .env; пусто — пускаем всех
_raw_ids = os.getenv("ALLOWED_CHAT_IDS", "")
ALLOWED_CHAT_IDS: set[int] = (
    {int(x.strip()) for x in _raw_ids.split(",") if x.strip()}
    if _raw_ids.strip()
    else set()
)

chat_histories: dict[int, list[dict]] = {}
chat_modes: dict[int, str] = {}

DEFAULT_MODE = "short"
MODE_NAMES = {
    "short": "Короткие ответы",
    "long": "Длинные ответы",
    "creative": "Креативные ответы",
    "teacher": "Учитель английского",
}

LOG_FILE = Path(__file__).with_name("chat_logs.jsonl")


def is_allowed(chat_id: int) -> bool:
    return not ALLOWED_CHAT_IDS or chat_id in ALLOWED_CHAT_IDS


def log_event(
    chat_id: int,
    role: str,
    event_type: str,
    *,
    mode: str | None = None,
    text: str | None = None,
):
    payload = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "chat_id": chat_id,
        "role": role,
        "event": event_type,
    }
    if mode is not None:
        payload["mode"] = mode
    if text is not None:
        payload["text"] = text

    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
            f.write("\n")
    except Exception:
        pass


def get_mode_settings(mode):
    if mode == "long":
        return 0.3, 1024, "Давай развёрнутые и подробные ответы."
    if mode == "creative":
        return 0.9, 768, "Отвечай креативно, с примерами и идеями."
    if mode == "teacher":
        return (
            0.4,
            768,
            (
                "Ты учитель английского. "
                "Отвечай на английском, исправляй ошибки, "
                "кратко объясняй важные моменты по-русски, если нужно."
            ),
        )
    return 0.1, 256, "Отвечай максимально кратко по делу."


def get_token():
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "RqUID": str(uuid.uuid4()),
        "Authorization": f"Basic {GIGACHAT_AUTH}",
    }
    data = f"scope={GIGACHAT_SCOPE}"
    response = requests.post(
        GIGACHAT_TOKEN_URL, headers=headers, data=data, verify=False
    )
    return response.json()["access_token"]


async def generate_response_stream(messages, temperature, max_tokens):
    loop = asyncio.get_event_loop()
    token = await loop.run_in_executor(None, get_token)

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
    }
    payload = {
        "model": GIGACHAT_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }

    connector = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        async with session.post(GIGACHAT_API_URL, headers=headers, json=payload) as resp:
            async for raw_line in resp.content:
                line = raw_line.decode("utf-8").strip()
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                    delta = chunk["choices"][0]["delta"].get("content", "")
                    if delta:
                        yield delta
                except (json.JSONDecodeError, KeyError):
                    continue


@bot.message_handler(commands=["start"])
async def send_welcome(message):
    chat_id = message.chat.id
    if not is_allowed(chat_id):
        return
    chat_histories[chat_id] = []
    chat_modes[chat_id] = DEFAULT_MODE
    log_event(chat_id, "system", "start", mode=DEFAULT_MODE, text="/start")
    text = (
        "Привет! Я бот с подключением к GigaChat 🚀\n\n"
        "Я запоминаю контекст диалога в пределах этого чата.\n\n"
        "Режимы:\n"
        "/mode_short — короткие ответы\n"
        "/mode_long — длинные ответы\n"
        "/mode_creative — креативные ответы\n"
        "/mode_teacher — учитель английского\n\n"
        "/mode — текущий режим\n"
        "/reset — сбросить историю диалога\n\n"
        "Напиши сообщение, и я отвечу."
    )
    await bot.send_message(chat_id, text=text)


@bot.message_handler(commands=["reset"])
async def reset_history(message):
    chat_id = message.chat.id
    if not is_allowed(chat_id):
        return
    chat_histories[chat_id] = []
    log_event(chat_id, "system", "reset", text="/reset")
    await bot.send_message(chat_id, "История диалога сброшена.")


@bot.message_handler(commands=["mode"])
async def show_mode(message):
    chat_id = message.chat.id
    if not is_allowed(chat_id):
        return
    mode = chat_modes.get(chat_id, DEFAULT_MODE)
    name = MODE_NAMES.get(mode, mode)
    await bot.send_message(chat_id, f"Текущий режим: {name}")


@bot.message_handler(commands=["mode_short"])
async def set_mode_short(message):
    chat_id = message.chat.id
    if not is_allowed(chat_id):
        return
    chat_modes[chat_id] = "short"
    log_event(chat_id, "system", "mode_change", mode="short", text="/mode_short")
    await bot.send_message(chat_id, "Режим: короткие ответы.")


@bot.message_handler(commands=["mode_long"])
async def set_mode_long(message):
    chat_id = message.chat.id
    if not is_allowed(chat_id):
        return
    chat_modes[chat_id] = "long"
    log_event(chat_id, "system", "mode_change", mode="long", text="/mode_long")
    await bot.send_message(message.chat.id, "Режим: длинные ответы.")


@bot.message_handler(commands=["mode_creative"])
async def set_mode_creative(message):
    chat_id = message.chat.id
    if not is_allowed(chat_id):
        return
    chat_modes[chat_id] = "creative"
    log_event(chat_id, "system", "mode_change", mode="creative", text="/mode_creative")
    await bot.send_message(message.chat.id, "Режим: креативные ответы.")


@bot.message_handler(commands=["mode_teacher"])
async def set_mode_teacher(message):
    chat_id = message.chat.id
    if not is_allowed(chat_id):
        return
    chat_modes[chat_id] = "teacher"
    log_event(chat_id, "system", "mode_change", mode="teacher", text="/mode_teacher")
    await bot.send_message(message.chat.id, "Режим: учитель английского.")


@bot.message_handler(content_types=["text"])
async def generate(message):
    chat_id = message.chat.id
    if not is_allowed(chat_id):
        return
    user_text = message.text
    history = chat_histories.setdefault(chat_id, [])
    mode = chat_modes.get(chat_id, DEFAULT_MODE)
    temperature, max_tokens, system_prompt = get_mode_settings(mode)

    log_event(chat_id, "user", "message", mode=mode, text=user_text)

    if not history or history[0].get("role") != "system":
        history.insert(0, {"role": "system", "content": system_prompt})
    else:
        history[0]["content"] = system_prompt
    history.append({"role": "user", "content": user_text})
    messages_to_send = history[-20:]

    sent = await bot.send_message(chat_id, "...")
    answer = ""
    buffer = ""

    async for chunk in generate_response_stream(messages_to_send, temperature, max_tokens):
        answer += chunk
        buffer += chunk
        # Обновляем сообщение каждые ~50 символов чтобы не спамить Telegram API
        if len(buffer) >= 50:
            try:
                await bot.edit_message_text(answer, chat_id, sent.message_id)
            except Exception:
                pass
            buffer = ""

    # Финальное обновление с полным текстом
    if answer:
        try:
            await bot.edit_message_text(
                answer, chat_id, sent.message_id, parse_mode="HTML"
            )
        except Exception:
            pass

    history.append({"role": "assistant", "content": answer})
    log_event(chat_id, "assistant", "message", mode=mode, text=answer)


async def setup_commands():
    commands = [
        types.BotCommand("start", "Запуск бота"),
        types.BotCommand("reset", "Сбросить историю диалога"),
        types.BotCommand("mode", "Текущий режим"),
        types.BotCommand("mode_short", "Короткие ответы"),
        types.BotCommand("mode_long", "Длинные ответы"),
        types.BotCommand("mode_creative", "Креативные ответы"),
        types.BotCommand("mode_teacher", "Учитель английского"),
    ]
    await bot.set_my_commands(commands)


def main():
    async def runner():
        await setup_commands()
        await bot.polling(non_stop=True, request_timeout=90)

    asyncio.run(runner())


if __name__ == "__main__":
    main()
