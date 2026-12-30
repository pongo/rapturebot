import unittest
from datetime import datetime
from unittest.mock import Mock, patch

import telegram

from src.dayof.valentine_day.handlers import draft_handlers
from src.dayof.valentine_day.helpers.helpers import replace_text_mentions
from src.dayof.valentine_day.model import CardDraftSelectHeart, VChat, VChatsUser


class ValentineHtmlTest(unittest.TestCase):
    def test_plain_text_uses_literal_html_characters(self):
        text = '@friend <3 > & &lt;'
        self.assertEqual(
            '@friend &lt;3 &gt; &amp; &amp;lt;',
            replace_text_mentions(text, []),
        )

    def test_mentions_use_utf16_offsets_and_escape_labels(self):
        text = '💚 < A&B > 😍 <C>!'
        first = telegram.MessageEntity(
            'text_mention', 5, 3, user=telegram.User(2, 'A&B', False))
        second = telegram.MessageEntity(
            'text_mention', 14, 3, user=telegram.User(3, '<C>', False))

        # The entity sequence need not be in text order. Emoji take two UTF-16 units.
        self.assertEqual(
            '💚 &lt; <a href="tg://user?id=2">A&amp;B</a> &gt; 😍 '
            '<a href="tg://user?id=3">&lt;C&gt;</a>!',
            replace_text_mentions(text, [(second, '<C>'), (first, 'A&B')]),
        )

    def test_plain_text_at_length_limit_is_not_rejected_after_escaping(self):
        sender = VChatsUser(1, {VChat(-1)}, False)
        recipient = VChatsUser(2, {VChat(-1)}, False)
        bot = Mock()
        text = '@friend ' + '<' * 769
        message = telegram.Message(
            10, telegram.User(1, 'sender', False), datetime(2020, 2, 14),
            telegram.Chat(1, 'private'), text=text,
        )
        with patch.object(draft_handlers, 'get_vuser', return_value=sender), \
                patch.object(draft_handlers, 'get_mentions', return_value={recipient}), \
                patch.object(draft_handlers, 'get_random_hearts', return_value=['💚']), \
                patch.object(draft_handlers, 'cache') as cache, \
                patch.object(draft_handlers, 'get_reply_markup'):
            draft_handlers.private_text_handler(bot, telegram.Update(1, message=message))
            draft = cache.set.call_args[0][1]
            self.assertIsInstance(draft, CardDraftSelectHeart)
            self.assertEqual('@friend ' + '&lt;' * 769, draft.text)

            cache.reset_mock()
            bot.reset_mock()
            message.text += '<'
            draft_handlers.private_text_handler(bot, telegram.Update(2, message=message))
            cache.set.assert_not_called()
            bot.send_message.assert_called_once_with(
                1, 'У тебя слишком длинный текст', parse_mode=telegram.ParseMode.HTML,
            )

    def test_sent_valentine_preserves_inline_mention_and_literal_text(self):
        sender = VChatsUser(1, {VChat(-1)}, False)
        recipient = VChatsUser(2, {VChat(-1)}, False)
        bot = Mock()
        query = Mock()
        query.from_user.id = 1
        text = '💚 A&B <3'
        message = telegram.Message(
            10, telegram.User(1, 'sender', False), datetime(2020, 2, 14),
            telegram.Chat(1, 'private'), text=text,
            entities=[telegram.MessageEntity(
                'text_mention', 3, 3, user=telegram.User(2, 'A&B', False))],
        )
        with patch.object(draft_handlers, 'get_vuser', return_value=sender), \
                patch.object(draft_handlers, 'get_mentions', return_value={recipient}), \
                patch.object(draft_handlers, 'get_random_hearts', return_value=['💚']), \
                patch.object(draft_handlers, 'cache') as cache, \
                patch.object(draft_handlers, 'get_reply_markup'), \
                patch.object(draft_handlers, 'StatsRedis'), \
                patch.object(draft_handlers, 'clear_random_hearts'):
            draft_handlers.private_text_handler(bot, telegram.Update(1, message=message))
            draft = cache.set.call_args[0][1]
            self.assertIsInstance(draft, CardDraftSelectHeart)
            chat_draft = draft.select_heart('💚', {-1: 'chat'})
            cache.get.side_effect = [chat_draft, None]
            draft_handlers.draft_chat_button_click_handler(
                bot, None, query, {'chat_id': -1},
            )

        outbound = bot.send_message.call_args_list[1]
        self.assertEqual(
            (-1, '💚  💚 <a href="tg://user?id=2">A&amp;B</a> &lt;3  💚\n\n#валентин'),
            outbound[0],
        )
        self.assertEqual(telegram.ParseMode.HTML, outbound[1]['parse_mode'])
