#!/usr/bin/env python3
"""Offline protocol-driver regressions; no Telegram accounts or I/O."""
import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

from telegram_e2e import Journey, JourneyError, View, load_steps


class Reply:
    pass


class Inline:
    def __init__(self, data=b"x"):
        self.data = data


class Other:
    pass


class Answer:
    def __init__(self, message=None):
        self.message = message


class Button:
    def __init__(self, text, kind, click=None):
        self.text = text
        self.button = NS(type=kind)
        self.data = getattr(kind, "data", None)
        self.calls = 0
        self.on_click = click

    async def click(self):
        self.calls += 1
        return self.on_click() if self.on_click else Answer()


BOT = NS(id=42)


def msg(i, text="", buttons=None, sender=42, out=False):
    return NS(id=i, raw_text=text, buttons=buttons, sender_id=sender, out=out)


class Client:
    def __init__(self):
        self.messages = {}
        self.sent = []
        self.on_send = None

    async def get_messages(self, bot, ids=None, limit=None):
        assert bot == BOT
        if ids is not None:
            return self.messages.get(ids)
        assert limit == 1
        return [self.messages[max(self.messages)]] if self.messages else []

    async def iter_messages(self, bot, min_id, reverse):
        assert bot == BOT and reverse
        for i in sorted(self.messages):
            if i > min_id:
                yield self.messages[i]

    async def send_message(self, bot, text, parse_mode):
        assert bot == BOT and parse_mode is None
        self.sent.append(text)
        i = max(self.messages, default=0) + 1
        outgoing = msg(i, text, sender=1, out=True)
        self.messages[i] = outgoing
        if self.on_send:
            self.on_send(i)
        return outgoing


def step(action, value, mode="either", contains=(), buttons=()):
    # Validate a full sequence, not a bare click.
    raw = [{"action": "send", "value": "/start", "expect": {"contains": ["home"]}},
           {"action": action, "value": value,
            "expect": {"mode": mode, "contains": list(contains), "buttons": list(buttons)}}]
    return load_steps(raw)[-1]


class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.c = Client()
        self.j = Journey(self.c, BOT, Reply, Inline, Answer, poll_interval=0.001)

    def current(self, message):
        self.c.messages[message.id] = message
        self.j.last = View.from_message(message)

    def test_scenario_validation(self):
        for raw in ([], [{"action": "click", "value": "x", "expect": {"contains": ["x"]}}],
                    [{"action": "send", "value": "x", "expect": {}}],
                    [{"action": "send", "value": "x", "expect": {"contains": [""]}}],
                    [{"action": "send", "value": "x", "expect": {"contains": "x"}}],
                    [{"action": "send", "value": "x", "expect": {"mode": "callback", "contains": ["x"]}}]):
            with self.subTest(raw=raw), self.assertRaises(JourneyError):
                load_steps(raw)

    async def test_new_response_ignores_old_wrong_sender_and_outgoing(self):
        self.c.messages[10] = msg(10, "ready")
        def reply(i):
            self.c.messages[i+1] = msg(i+1, "ready", sender=3)
            self.c.messages[i+2] = msg(i+2, "ready", sender=1, out=True)
            self.c.messages[i+3] = msg(i+3, "ready", [[Button("menu", Reply())]])
        self.c.on_send = reply
        kind, view = await self.j.step(step("send", "/start", "new", ("ready",), ("menu",)), 0.2)
        self.assertEqual((kind, view.message_id, self.c.sent), ("new", 14, ["/start"]))

    async def test_inline_edit_detects_changed_callback_even_same_text(self):
        def edit():
            self.c.messages[5] = msg(5, "menu", [[Button("next", Inline(b"new"))]])
            return Answer()
        button = Button("next", Inline(b"old"), edit)
        self.current(msg(5, "menu", [[button]]))
        kind, view = await self.j.step(step("click", "next", "edit", ("menu",)), 0.2)
        self.assertEqual((kind, view.message_id, button.calls), ("edit", 5, 1))
        self.assertEqual(view.keys[0][0][2], b"new")

    async def test_replacement_after_delete(self):
        def replace():
            del self.c.messages[5]
            self.c.messages[6] = msg(6, "saved")
            return Answer()
        button = Button("save", Inline(), replace)
        self.current(msg(5, "draft", [[button]]))
        kind, view = await self.j.step(step("click", "save", "either", ("saved",)), 0.2)
        self.assertEqual((kind, view.message_id, button.calls), ("new", 6, 1))

    async def test_stale_current_screen_rejected_before_dispatch(self):
        button = Button("go", Inline())
        self.current(msg(5, "menu", [[button]]))
        self.c.messages[5] = msg(5, "menu", [[Button("go", Inline(b"changed"))]])
        with self.assertRaisesRegex(JourneyError, "previous_screen_changed"):
            await self.j.step(step("click", "go", "new", ("ready",)), 0.2)
        self.assertEqual(button.calls, 0)
        self.assertFalse(self.j.action_attempted)

    async def test_ambiguous_and_unsupported_buttons_never_clicked(self):
        for buttons, error in (([Button("go", Reply()), Button("go", Inline())],
                                "button_missing_or_ambiguous"),
                               ([Button("go", Other())], "unsupported_button_type")):
            self.current(msg(5, "menu", [buttons]))
            with self.assertRaisesRegex(JourneyError, error):
                await self.j.step(step("click", "go", "new", ("ready",)), 0.2)
            self.assertEqual(sum(b.calls for b in buttons), 0)

    async def test_callback_only_requires_actual_answer(self):
        button = Button("go", Inline(), lambda: Answer("saved"))
        self.current(msg(5, "menu", [[button]]))
        kind, view = await self.j.step(step("click", "go", "callback", ("saved",)), 0.2)
        self.assertEqual((kind, view.text, view.message_id), ("callback", "saved", 5))
        self.assertEqual(self.j.last.text, "menu")
        button.on_click = lambda: NS(message="saved")
        with self.assertRaisesRegex(JourneyError, "callback_expectation_unmet"):
            await self.j.step(step("click", "go", "callback", ("saved",)), 0.2)

    async def test_callback_only_on_reply_keyboard_is_rejected(self):
        button = Button("go", Reply())
        self.current(msg(5, "menu", [[button]]))
        with self.assertRaisesRegex(JourneyError, "callback_requires_inline_button"):
            await self.j.step(step("click", "go", "callback", ("ready",)), 0.2)
        self.assertEqual(button.calls, 0)

    async def test_unchanged_screen_never_proves_edit(self):
        button = Button("go", Inline())
        self.current(msg(5, "menu", [[button]]))
        with self.assertRaises(TimeoutError):
            await self.j.step(step("click", "go", "edit", ("menu",)), 0.02)
        self.assertEqual(button.calls, 1)
        self.assertTrue(self.j.action_attempted)

    async def test_unknown_ack_uses_readback_without_resend(self):
        def edit():
            self.c.messages[5] = msg(5, "saved")
            return None
        button = Button("save", Inline(), edit)
        self.current(msg(5, "menu", [[button]]))
        kind, view = await self.j.step(step("click", "save", "edit", ("saved",)), 0.2)
        self.assertEqual((kind, view.text, self.j.ack, button.calls), ("edit", "saved", "unknown", 1))

    async def test_dispatch_failure_never_replays(self):
        def lost():
            raise OSError("transport lost")
        button = Button("go", Inline(), lost)
        self.current(msg(5, "menu", [[button]]))
        with self.assertRaises(OSError):
            await self.j.step(step("click", "go", "new", ("ready",)), 0.2)
        self.assertEqual((button.calls, self.j.stage, self.j.ack), (1, "dispatch", "unknown"))


class ScenarioTests(unittest.TestCase):
    def test_committed_scenarios_validate(self):
        root = Path(__file__).parent / "fixtures"
        for path in sorted(root.glob("telegram_e2e_*.json")):
            with self.subTest(path=path.name):
                self.assertTrue(load_steps(json.loads(path.read_text(encoding="utf-8"))))
        self.assertTrue((root / "telegram_e2e_admin_draft.json").is_file())
        self.assertTrue((root / "telegram_e2e_customer_home.json").is_file())


@unittest.skipUnless(importlib.util.find_spec("telethon"), "optional Telethon")
class InstalledTelethonTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_button_and_callback_request_without_network(self):
        from telethon import TelegramClient
        from telethon.sessions import MemorySession
        from telethon.tl import types, functions
        from telethon.tl.custom.messagebutton import MessageButton

        class OfflineClient:
            def __init__(self):
                self.requests = []

            async def __call__(self, request):
                self.requests.append(request)
                return types.messages.BotCallbackAnswer(cache_time=0, message="done")

        client = OfflineClient()
        peer = types.InputPeerUser(user_id=42, access_hash=0)
        inline = types.KeyboardInlineButton(
            text="test", type=types.InlineButtonTypeCallback(data=b"fixture"))
        button = MessageButton(client, inline, peer, peer, 5)
        self.assertEqual(View.from_message(msg(5, "text", [[button]])).keys[0][0][2], b"fixture")
        journey = Journey(client, BOT, types.ButtonTypeDefault,
                          types.InlineButtonTypeCallback, types.messages.BotCallbackAnswer)
        self.assertIs(journey.select_button(msg(5, buttons=[[button]]), "test"), button)
        answer = await button.click()
        self.assertIsInstance(answer, types.messages.BotCallbackAnswer)
        request, = client.requests
        self.assertIsInstance(request, functions.messages.GetBotCallbackAnswerRequest)
        self.assertEqual((request.msg_id, request.data), (5, b"fixture"))
        # Constructor compatibility only; never connect or authorize a user.
        telegram = TelegramClient(MemorySession(), 1, "fixture",
                                  request_retries=0, connection_retries=0,
                                  auto_reconnect=False, receive_updates=False,
                                  flood_sleep_threshold=0, raise_last_call_error=True)
        self.assertIsNone(telegram.session.auth_key)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(__import__(__name__))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(json.dumps({"status": "PASS" if result.wasSuccessful() else "FAIL",
                      "cases": result.testsRun - len(result.skipped),
                      "skipped": len(result.skipped), "telegram_network": "not_run"}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
