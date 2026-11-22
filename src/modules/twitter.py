import re
from typing import Optional, Tuple

import requests
import telegram
from telegram import MessageEntity, ChatAction

from src.config import CONFIG
from src.modules.bayanometer import Bayanometer
from src.utils.logger_helpers import get_logger
from src.utils.send_video_helpers import pick_one

logger = get_logger(__name__)
DOWNLOADER_API = "http://localhost:3001/api/v1"
re_twitter_url = re.compile(r"https?://(?:x|twitter).com/([0-9-a-zA-Z_]{1,20})/status/([0-9]*)")
twitter_third_api_key = CONFIG.get('twitter_third_api_key', None)


def get_first_twitter_id_from_message(message: telegram.Message) -> Tuple[Optional[str], Optional[str]]:
    twits = [
        parse_twitter_id(n)
        for n in message.parse_entities([MessageEntity.URL]).values()
    ]
    for twitter_username, twitter_id in twits:
        if twitter_id is not None:
            return twitter_username, twitter_id
    return None, None


def parse_twitter_id(text: str) -> Tuple[Optional[str], Optional[str]]:
    m = re_twitter_url.search(text)
    try:
        if m:
            return m.group(1), m.group(2)
        return None, None
    except Exception as _:
        return None, None


def process_message_for_twitter(message: telegram.Message) -> bool:
    """
    Отправляет видео из первой твиттер-ссылки, если она есть
    :return: False, если твиттер-ссылки нет
    """
    if twitter_third_api_key is None:
        return False
    twitter_username, twitter_id = get_first_twitter_id_from_message(message)
    if twitter_id is None:
        return False
    call(message, twitter_username, twitter_id)
    return True


def call(message: telegram.Message, twitter_username: str, twitter_id: str):
    try:
        message.chat.send_action(action=ChatAction.UPLOAD_VIDEO)
        r = fetch_post(twitter_id)
        if r is None:
            logger.error(f"Third twitter api returns None for {twitter_id}")
            message.reply_text(f"https://vxtwitter.com/{twitter_username}/status/{twitter_id}")
            return
        text, images, videos = r

        videos = [pick_one(variants, best_quality=True) for variants in videos]
        send_telegram(message, text, images, videos)
    except Exception as e:
        logger.error("Failed to process Twitter %s: %s", twitter_id, type(e).__name__)


def send_telegram(message: telegram.Message, text, images, videos) -> bool:
    response = requests.post(
        f"{DOWNLOADER_API}/send-telegram",
        json={
            "bot_token": message.bot.token,
            "chat_id": message.chat.id,
            "reply_to_message_id": message.message_id,
            "text": text,
            "images": images,
            "videos": videos,
            "mode": "album",
        },
        timeout=(5, 900),
        allow_redirects=False,
    )
    result = response.json()
    ok = result["ok"]
    delivery = result["value"] if ok else result["error"]
    sent_images = [
        telegram.Message.de_json(photo, message.bot)
        for photo in delivery.get("photo_messages", [])
    ]
    if sent_images:
        Bayanometer.check_sent_images(message.bot, message, sent_images)
    if not ok:
        logger.error("Twitter Telegram delivery failed for %s:%s: %s",
                     message.chat.id, message.message_id, delivery["code"])
    return ok


def fetch_post(twitter_id):
    # return "caption", ["https://download.samplelib.com/jpeg/sample-clouds-400x300.jpg"], []
    # return "", [], ["https://download.samplelib.com/mp4/sample-5s.mp4"]
    # return "caption", ["https://download.samplelib.com/jpeg/sample-clouds-400x300.jpg", "https://telegram.org/example/photo.jpg"], ["https://telegram.org/example/video.mp4"]

    r = requests.post(f"{DOWNLOADER_API}/twitter", json={"id": twitter_id})
    res = r.json()
    if not res['ok']:
        logger.error(res)
        return None

    text = res["value"]["text"]
    videos = res["value"]["videos"]
    images = res["value"]["images"]
    return text, images, videos
