import re

import requests
import telegram
from telegram import MessageEntity, ChatAction

from src.utils.logger_helpers import get_logger

logger = get_logger(__name__)
re_tiktok_url = re.compile(r"^https:\/\/(www|m|vm|vt)\.tiktok\.com\/.+$")

DOWNLOADER_API = "http://localhost:3001/api/v1"


def get_first_tiktok_url_from_message(message: telegram.Message):
    message_entities = [
        n
        for n in message.parse_entities([MessageEntity.URL]).values()
        if re_tiktok_url.match(n)
    ]
    return message_entities[0] if message_entities else None


def process_message_for_tiktok(message: telegram.Message) -> bool:
    url = get_first_tiktok_url_from_message(message)
    if url is None:
        return False
    url = url.replace('vt.tiktok', 'vm.tiktok')
    call(message, url)
    return True


def call(message: telegram.Message, url: str):
    try:
        message.chat.send_action(action=ChatAction.UPLOAD_VIDEO)
        videos = fetch_api(url)
        if videos and send_telegram(message, videos):
            return
    except (requests.RequestException, ValueError):
        logger.error("TikTok downloader request failed for %s", url)
    except telegram.error.TelegramError:
        logger.error("Could not send TikTok upload action for %s", url)

    try:
        send_vxtiktok(message, url)
    except telegram.error.TelegramError:
        logger.error("Could not send TikTok fallback for %s", url)


def send_vxtiktok(message: telegram.Message, url: str):
    message.reply_text(url.replace("tiktok.com", "vxtiktok.com"))


def send_telegram(message: telegram.Message, videos):
    response = requests.post(
        f"{DOWNLOADER_API}/send-telegram",
        json={
            "bot_token": message.bot.token,
            "chat_id": message.chat.id,
            "reply_to_message_id": message.message_id,
            "videos": videos,
            "mode": "first_available",
        },
        timeout=(5, 900),
        allow_redirects=False,
    )
    return response.status_code == 200 and response.json().get("ok") is True


def fetch_api(url: str):
    response = requests.post(
        f"{DOWNLOADER_API}/tiktok-video",
        json={"video": url},
        timeout=(5, 120),
    )
    response.raise_for_status()
    result = response.json()
    if not result["ok"]:
        return None
    return result["value"]["videos"]
