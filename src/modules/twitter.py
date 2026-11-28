import re
from contextlib import suppress
from typing import List, Optional, Tuple, TypedDict

import requests
import telegram
from telegram import ChatAction, MessageEntity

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
    with suppress(telegram.error.TelegramError):
        message.chat.send_action(action=ChatAction.UPLOAD_VIDEO)

    try:
        album = fetch_post(twitter_id)
        if album is not None:
            ok, should_refresh = send_telegram(message, album)
            if should_refresh:
                refreshed = fetch_post(twitter_id)
                if refreshed is not None and album_media(refreshed) != album_media(album):
                    ok, _ = send_telegram(message, refreshed)
            if ok:
                return
    except (requests.RequestException, ValueError, KeyError, TypeError, IndexError) as error:
        logger.error("Twitter downloader request failed for %s (%s)", twitter_id, type(error).__name__)

    try:
        # https://github.com/Kyrela/FixTweetBot/blob/main/FIXERS.md
        message.reply_text(f"https://fxtwitter.com/{twitter_username}/status/{twitter_id}")
    except telegram.error.TelegramError as error:
        logger.error("Twitter fallback reply failed for %s (%s)", twitter_id, type(error).__name__)


class AlbumMedia(TypedDict):
    text: str
    images: List[str]
    videos: List[str]


class TwitterAlbum(AlbumMedia, total=False):
    quote: AlbumMedia


def prepare_album(post) -> TwitterAlbum:
    return {
        "text": post["text"],
        "images": post["images"],
        "videos": [pick_one(variants, best_quality=True) for variants in post["videos"]],
    }


def album_media(album):
    quote = album.get("quote", {})
    return album["images"], album["videos"], quote.get("images", []), quote.get("videos", [])


def send_telegram(message: telegram.Message, album) -> Tuple[bool, bool]:
    response = requests.post(
        f"{DOWNLOADER_API}/send-telegram",
        json={
            "bot_token": message.bot.token,
            "chat_id": message.chat.id,
            "reply_to_message_id": message.message_id,
            **album,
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
            logger.error("Twitter sent photo processing failed for %s:%s (%s)",
                         message.chat.id, message.message_id, type(error).__name__)
    should_refresh = (
        not ok
        and delivery.get("code") == "VIDEO_DOWNLOAD_FAILED"
        and delivery.get("message_ids") == []
    )
    return ok, should_refresh


def fetch_post(twitter_id: str) -> Optional[TwitterAlbum]:
    # return "caption", ["https://download.samplelib.com/jpeg/sample-clouds-400x300.jpg"], []
    # return {"text": "", "images": [], "videos": ["https://download.samplelib.com/mp4/sample-5s.mp4"]}
    # return "caption", ["https://download.samplelib.com/jpeg/sample-clouds-400x300.jpg", "https://telegram.org/example/photo.jpg"], ["https://telegram.org/example/video.mp4"]

    r = requests.post(f"{DOWNLOADER_API}/twitter", json={"id": twitter_id},
                      timeout=(5, 900), allow_redirects=False)
    res = r.json()
    if not res['ok']:
        return None

    post = res["value"]
    album = prepare_album(post)
    if "quote" in post:
        album["quote"] = prepare_album(post["quote"])
    return album if any(album.values()) else None
