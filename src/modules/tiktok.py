import re
from contextlib import suppress
from typing import List, Optional, Tuple

import requests
import telegram
from telegram import ChatAction, MessageEntity

from src.utils.logger_helpers import get_logger

logger = get_logger(__name__)
re_tiktok_url = re.compile(r"^https:\/\/(www|m|vm|vt)\.tiktok\.com\/.+$")

DOWNLOADER_API = "http://127.0.0.1:3001/api/v1"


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
    with suppress(telegram.error.TelegramError):
        message.chat.send_action(action=ChatAction.UPLOAD_VIDEO)

    try:
        videos = fetch_api(url)
        if videos:
            ok, should_refresh = send_telegram(message, videos)
            if should_refresh:
                refreshed = fetch_api(url)
                if refreshed and refreshed != videos:
                    ok, _ = send_telegram(message, refreshed)
            if ok:
                return
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        logger.error("TikTok downloader request failed for %s:%s (%s)",
                     message.chat.id, message.message_id, type(error).__name__)

    try:
        send_vxtiktok(message, url)
    except telegram.error.TelegramError as error:
        logger.error("TikTok fallback reply failed for %s:%s (%s)",
                     message.chat.id, message.message_id, type(error).__name__)


def send_vxtiktok(message: telegram.Message, url: str):
    # https://github.com/Kyrela/FixTweetBot/blob/main/FIXERS.md
    message.reply_text(url.replace("tiktok.com", "kktiktok.com"))


def send_telegram(message: telegram.Message, videos) -> Tuple[bool, bool]:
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
    result = response.json()
    ok = result["ok"]
    if not isinstance(ok, bool):
        raise ValueError("Invalid delivery status")
    if ok:
        return True, False
    error = result["error"]
    should_refresh = error.get("code") == "VIDEO_DOWNLOAD_FAILED" and error.get("message_ids") == []
    return False, should_refresh


def fetch_api(url: str) -> Optional[List[str]]:
    # return ["https://download.samplelib.com/mp4/sample-5s.mp4"]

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
