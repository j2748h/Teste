import os
import html
import logging
from typing import Dict, List

import httpx
from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-5-chat").strip()
BOT_SYSTEM_PROMPT = os.getenv(
    "BOT_SYSTEM_PROMPT",
    "Você é um assistente útil, claro e objetivo. Responda em português do Brasil."
).strip()

if not TELEGRAM_BOT_TOKEN:
    raise ValueError("TELEGRAM_BOT_TOKEN não foi definido no .env")

if not OPENROUTER_API_KEY:
    raise ValueError("OPENROUTER_API_KEY não foi definido no .env")

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Memória simples em RAM por chat
chat_histories: Dict[int, List[Dict[str, str]]] = {}

MAX_HISTORY_MESSAGES = 12


def get_history(chat_id: int) -> List[Dict[str, str]]:
    if chat_id not in chat_histories:
        chat_histories[chat_id] = [{"role": "system", "content": BOT_SYSTEM_PROMPT}]
    return chat_histories[chat_id]


def trim_history(history: List[Dict[str, str]]) -> List[Dict[str, str]]:
    if len(history) <= MAX_HISTORY_MESSAGES + 1:
        return history
    system_msg = history[0]
    trimmed = [system_msg] + history[-MAX_HISTORY_MESSAGES:]
    return trimmed


async def ask_openrouter(messages: List[Dict[str, str]]) -> str:
    url = "https://openrouter.ai/api/v1/chat/completions"

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        # opcionais, mas úteis:
        "HTTP-Referer": "https://seu-projeto.local",
        "X-Title": "Bot Telegram OpenRouter"
    }

    payload = {
        "model": OPENROUTER_MODEL,
        "messages": messages,
        "temperature": 0.7
    }

    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()

    try:
        return data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError) as exc:
        logger.exception("Resposta inesperada da OpenRouter: %s", data)
        raise RuntimeError("A OpenRouter retornou um formato inesperado.") from exc


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    chat_histories[chat_id] = [{"role": "system", "content": BOT_SYSTEM_PROMPT}]

    await update.message.reply_text(
        "Oi. Seu bot com OpenRouter está funcionando.\n\n"
        "Me manda uma mensagem para testar.\n"
        "Comandos:\n"
        "/start - reinicia a conversa\n"
        "/limpar - apaga o histórico deste chat\n"
        "/modelo - mostra o modelo atual"
    )


async def limpar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    chat_histories[chat_id] = [{"role": "system", "content": BOT_SYSTEM_PROMPT}]
    await update.message.reply_text("Histórico apagado com sucesso.")


async def modelo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(f"Modelo atual: {OPENROUTER_MODEL}")


async def responder(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return

    user_text = update.message.text.strip()
    chat_id = update.effective_chat.id

    history = get_history(chat_id)
    history.append({"role": "user", "content": user_text})
    history = trim_history(history)
    chat_histories[chat_id] = history

    try:
        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)

        resposta = await ask_openrouter(history)

        chat_histories[chat_id].append({"role": "assistant", "content": resposta})
        chat_histories[chat_id] = trim_history(chat_histories[chat_id])

        # Escapa HTML básico para evitar erro no Telegram
        safe_text = html.escape(resposta)

        # Telegram tem limite por mensagem
        limite = 4000
        for i in range(0, len(safe_text), limite):
            await update.message.reply_text(safe_text[i:i+limite], parse_mode="HTML")

    except httpx.HTTPStatusError as e:
        logger.exception("Erro HTTP OpenRouter")
        await update.message.reply_text(
            f"Erro da API: {e.response.status_code}\n{e.response.text[:1000]}"
        )
    except Exception as e:
        logger.exception("Erro geral")
        await update.message.reply_text(f"Ocorreu um erro: {str(e)}")


def main() -> None:
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("limpar", limpar))
    app.add_handler(CommandHandler("modelo", modelo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, responder))

    logger.info("Bot iniciado.")
    app.run_polling()


if __name__ == "__main__":
    main()
