import re
from contextlib import suppress
from typing import List, NamedTuple, Optional, Tuple

import requests
import telegram
from telegram import ChatAction, MessageEntity

from src.modules.bayanometer import Bayanometer
from src.utils.callback_helpers import get_callback_data
from src.utils.logger_helpers import get_logger

logger = get_logger(__name__)
CACHE_PREFIX = 'instagram'
MODULE_NAME = CACHE_PREFIX
callback_upload_video = 'instagram_upload_video'
re_instagram_url = re.compile(r"instagram\.com\S*?\/(?:p|tv|reels?)\/([\w-]+)\/?")
re_instagram_story = re.compile(r"instagram.com/stories/(?:\S+)/(\d+)/?")
SEND_VIDEO_SIZE_LIMIT = 50 * 1048576  # 50mb https://core.telegram.org/bots/api#sendvideo


def extend_initial_data(data: dict) -> dict:
    initial = {"name": CACHE_PREFIX, "module": MODULE_NAME}
    result = {**initial, **data}
    return result


def get_reply_markup(buttons) -> Optional[telegram.InlineKeyboardMarkup]:
    """
    Инлайн-кнопки под сообщением
    """
    if not buttons:
        return None
    keyboard = []
    for line in buttons:
        keyboard.append([
            telegram.InlineKeyboardButton(
                button_title,
                callback_data=(get_callback_data(button_data)))
            for button_title, button_data in line
        ])
    return telegram.InlineKeyboardMarkup(keyboard)


def get_first_instagram_post_id_from_message(message: telegram.Message):
    posts = [
        parse_instagram_post_id(n)
        for n in message.parse_entities([MessageEntity.URL]).values()
    ]
    for post in posts:
        if post is not None:
            return post[0], post[1]
    return None


def get_first_instagram_story_id_from_message(message: telegram.Message):
    stories = [
        parse_instagram_story_id(n)
        for n in message.parse_entities([MessageEntity.URL]).values()
    ]
    for story in stories:
        if story is not None:
            return story[0], story[1]
    return None


def parse_instagram_post_id(text: str):
    m = re_instagram_url.search(text)
    try:
        return (m.group(1), text) if m else None
    except Exception as _:
        return None


def parse_instagram_story_id(text: str):
    m = re_instagram_story.search(text)
    try:
        return (m.group(1), text) if m else None
    except Exception as _:
        return None


def get_first_instagram_share_url(message: telegram.Message):
    for url in message.parse_entities([MessageEntity.URL]).values():
        if 'instagram.com/share/' in url:
            return url
    return None


def get_post_from_share(message: telegram.Message):
    share_url = get_first_instagram_share_url(message)
    if not share_url:
        return None

    # через редирект получаем настоящую ссылку
    r = requests.head(share_url, allow_redirects=True)
    return parse_instagram_post_id(r.url)


def process_message_for_instagram(message: telegram.Message) -> bool:
    post = get_post_from_share(message)  # instagram.com/share/ links
    if post is not None:
        post_id, url = post
        call(message, post_id, url)
        return True

    post = get_first_instagram_post_id_from_message(message)
    if post is not None:
        post_id, url = post
        call(message, post_id, url)
        return True

    story = get_first_instagram_story_id_from_message(message)
    if story is not None:
        story_id, url = story
        call(message, story_id, url, story=True)
        return True

    return False


def call(message: telegram.Message, post_id: str, url: str, story=False):
    with suppress(telegram.error.TelegramError):
        message.chat.send_action(action=ChatAction.UPLOAD_PHOTO)

    try:
        media = fetch_post(post_id, url, story)
        if media is not None:
            delivery = send_telegram(message, *media)
            if delivery.should_refresh:
                refreshed = fetch_post(post_id, url, story)
                if refreshed is not None and refreshed != media:
                    delivery = send_telegram(message, *refreshed)
            if delivery.ok:
                return
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        logger.error("Instagram downloader request failed for %s (%s)", post_id, type(error).__name__)

    try:
        # kk, fx, og, zz, fxig.seria.moe
        # https://github.com/Kyrela/FixTweetBot/blob/main/FIXERS.md
        # https://www.raycast.com/eggsy/fix-link-embeds
        message.reply_text(url.replace('instagram.com', 'kkinstagram.com', 1))
    except telegram.error.TelegramError as error:
        logger.error("Instagram fallback reply failed for %s (%s)", post_id, type(error).__name__)


class DeliveryResult(NamedTuple):
    ok: bool
    should_refresh: bool


def send_telegram(message: telegram.Message, images, videos) -> DeliveryResult:
    response = requests.post(
        "http://127.0.0.1:3001/api/v1/send-telegram",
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
    check_sent_photos(message, delivery.get("photo_messages", []))
    should_refresh = (
        not ok
        and delivery.get("code") == "VIDEO_DOWNLOAD_FAILED"
        and delivery.get("message_ids") == []
    )
    return DeliveryResult(ok, should_refresh)


def check_sent_photos(message: telegram.Message, photos):
    if not photos:
        return
    try:
        sent_images = [telegram.Message.de_json(photo, message.bot) for photo in photos]
        Bayanometer.check_sent_images(message.bot, message, sent_images)
    except Exception as error:
        logger.error("Instagram sent photo processing failed for %s:%s (%s)",
                     message.chat.id, message.message_id, type(error).__name__)


def fetch_post(post_id: str, url: str, story: bool = False) -> Optional[Tuple[List[str], List[str]]]:
    # return [], ["https://download.samplelib.com/mp4/sample-5s.mp4"]
    # return ["https://download.samplelib.com/jpeg/sample-clouds-400x300.jpg"], []
    # return [
    #            "https://download.samplelib.com/jpeg/sample-clouds-400x300.jpg",
    #            "https://download.samplelib.com/jpeg/sample-city-park-400x300.jpg",
    #            "https://download.samplelib.com/jpeg/sample-birch-400x300.jpg",
    #            "https://download.samplelib.com/jpeg/sample-red-400x300.jpg",
    #            "https://download.samplelib.com/jpeg/sample-green-400x300.jpg",
    #            "https://download.samplelib.com/jpeg/sample-blue-400x300.jpg",
    #            "https://download.samplelib.com/jpeg/sample-red-200x200.jpg",
    #            "https://download.samplelib.com/jpeg/sample-green-200x200.jpg",
    #            "https://download.samplelib.com/jpeg/sample-blue-200x200.jpg",
    #            "https://download.samplelib.com/jpeg/sample-red-100x75.jpg",
    #            "https://download.samplelib.com/jpeg/sample-green-100x75.jpg",
    #            # "https://download.samplelib.com/jpeg/sample-blue-100x75.jpg"
    #        ], []
    # return ["https://download.samplelib.com/jpeg/sample-clouds-400x300.jpg", "https://telegram.org/example/photo.jpg"], ["https://telegram.org/example/video.mp4"]
    # return None

    if story:
        endpoint = 'http://127.0.0.1:3001/api/v1/instagram_story'
        data = {"id": post_id, "url": url}
    else:
        endpoint = 'http://127.0.0.1:3001/api/v2/instagram'
        data = {"post_id": post_id}
    r = requests.post(endpoint, json=data, timeout=(5, 900), allow_redirects=False)
    res = r.json()
    if res['ok'] is False:
        return None
    if res['ok'] is not True:
        raise ValueError("Invalid Instagram lookup status")

    videos = res["value"]["videos"]
    images = res["value"]["images"]
    if not all(isinstance(urls, list) and all(isinstance(item, str) for item in urls)
               for urls in (images, videos)):
        raise ValueError("Invalid Instagram media URLs")
    if not images and not videos:
        return None
    return images, videos
