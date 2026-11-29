import re
from contextlib import suppress
from typing import List, NamedTuple, Optional, Tuple

import requests
import telegram
from telegram import MessageEntity, ChatAction

from src.modules.bayanometer import Bayanometer
from src.utils.logger_helpers import get_logger

logger = get_logger(__name__)
DOWNLOADER_API = "http://127.0.0.1:3001/api/v1"
re_threads_url = re.compile(r"^https://www\.threads\.com/@[\w.-_]+/post/[\w\-_]+")
CACHE_PREFIX = 'threads'
MODULE_NAME = CACHE_PREFIX


def get_first_threads_url_from_message(message: telegram.Message):
    message_entities = [
        n
        for n in message.parse_entities([MessageEntity.URL]).values()
        if re_threads_url.match(n)
    ]
    return message_entities[0] if message_entities else None


def get_first_threads_share_url(message: telegram.Message):
    for url in message.parse_entities([MessageEntity.URL]).values():
        if 'threads.com/share/' in url:
            return url
    return None


def get_post_from_share(message: telegram.Message):
    share_url = get_first_threads_share_url(message)
    if not share_url:
        return None

    # Get the canonical post URL through the redirect.
    response = requests.head(share_url, allow_redirects=True)
    return response.url


def process_message_for_threads(message: telegram.Message) -> bool:
    url = get_post_from_share(message)
    if url is not None:
        call(message, url)
        return True

    url = get_first_threads_url_from_message(message)
    if url is None:
        return False
    call(message, url)
    return True


def call(message: telegram.Message, url: str):
    with suppress(telegram.error.TelegramError):
        message.chat.send_action(action=ChatAction.UPLOAD_PHOTO)

    try:
        media = fetch_post(url)
        if media is not None:
            delivery = send_telegram(message, *media)
            if delivery.should_refresh:
                refreshed = fetch_post(url)
                if refreshed is not None and refreshed != media:
                    delivery = send_telegram(message, *refreshed)
            if delivery.ok:
                return
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        logger.error("Threads downloader request failed for %s:%s (%s)",
                     message.chat.id, message.message_id, type(error).__name__)

    try:
        message.reply_text(f"Не удалось отправить все медиа из Threads.")
    except telegram.error.TelegramError as error:
        logger.error("Threads fallback reply failed for %s:%s (%s)",
                     message.chat.id, message.message_id, type(error).__name__)


class DeliveryResult(NamedTuple):
    ok: bool
    should_refresh: bool


def send_telegram(message: telegram.Message, images, videos) -> DeliveryResult:
    response = requests.post(
        f"{DOWNLOADER_API}/send-telegram",
        json={
            "bot_token": message.bot.token,
            "chat_id": message.chat.id,
            "reply_to_message_id": message.message_id,
            "images": images,
            "videos": videos,
            "mode": "album",
        },
        timeout=(5, 900),
        allow_redirects=False,
    )
    result = response.json()
    ok = result["ok"]
    if not isinstance(ok, bool):
        raise ValueError("Invalid delivery status")
    delivery = result["value"] if ok else result["error"]
    photos = delivery.get("photo_messages", [])
    if photos:
        try:
            sent_images = [telegram.Message.de_json(photo, message.bot) for photo in photos]
            Bayanometer.check_sent_images(message.bot, message, sent_images)
        except Exception as error:
            logger.error("Threads sent photo processing failed for %s:%s (%s)",
                         message.chat.id, message.message_id, type(error).__name__)
    should_refresh = (
        not ok
        and delivery.get("code") == "VIDEO_DOWNLOAD_FAILED"
        and delivery.get("message_ids") == []
    )
    return DeliveryResult(ok, should_refresh)


def fetch_post(url: str) -> Optional[Tuple[List[str], List[str]]]:
    # return [], ["https://download.samplelib.com/mp4/sample-5s.mp4"]
    # return ["https://download.samplelib.com/jpeg/sample-clouds-400x300.jpg"], []
    # return ["https://download.samplelib.com/jpeg/sample-clouds-400x300.jpg", "https://telegram.org/example/photo.jpg"], ["https://telegram.org/example/video.mp4"]
    # return None

    r = requests.post(f"{DOWNLOADER_API}/threads", json={"url": url},
                      timeout=(5, 900), allow_redirects=False)
    res = r.json()
    if res["ok"] is False:
        return None
    if res["ok"] is not True:
        raise ValueError("Invalid Threads lookup status")

    videos = res["value"]["videos"]
    images = res["value"]["images"]
    if not images and not videos:
        return None
    return images, videos
