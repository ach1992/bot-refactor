#!/usr/bin/env python3
"""Opt-in MTProto conversation tests against an operator-owned test bot.

No login, account creation, production configuration, financial simulation or
Bot API update fabrication. An already authorized, dedicated user session is
required; the installed bot and its database remain the acceptance owners.
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import sys


class JourneyError(RuntimeError):
    """A classified failure; never contains a message body or credential."""


@dataclass(frozen=True)
class View:
    message_id: int
    text: str
    keys: tuple

    @classmethod
    def from_message(cls, message):
        keys = tuple(
            tuple((b.text, type(b.button.type).__name__, b.data) for b in row)
            for row in (message.buttons or [])
        )
        return cls(message.id, message.raw_text or "", keys)

    @property
    def labels(self):
        return tuple(b[0] for row in self.keys for b in row)


@dataclass(frozen=True)
class Step:
    action: str
    value: str
    mode: str
    text: tuple[str, ...]
    buttons: tuple[str, ...]

    def matches(self, view):
        return (all(s in view.text for s in self.text)
                and all(s in view.labels for s in self.buttons))


def load_steps(raw):
    """Validate the entire scenario before connecting/sending anything."""
    if not isinstance(raw, list) or not raw:
        raise JourneyError("scenario_requires_steps")
    result = []
    for item in raw:
        if not isinstance(item, dict) or set(item) != {"action", "value", "expect"}:
            raise JourneyError("invalid_step")
        action, value, expect = item["action"], item["value"], item["expect"]
        if action not in ("send", "click") or not isinstance(value, str) or not value:
            raise JourneyError("invalid_action")
        if not isinstance(expect, dict) or set(expect) - {"mode", "contains", "buttons"}:
            raise JourneyError("invalid_expectation")
        mode = expect.get("mode", "either")
        if mode not in ("new", "edit", "either", "callback"):
            raise JourneyError("invalid_response_mode")
        text = expect.get("contains", [])
        buttons = expect.get("buttons", [])
        for terms in (text, buttons):
            if not isinstance(terms, list) or any(
                not isinstance(t, str) or not t for t in terms
            ):
                raise JourneyError("invalid_match_terms")
        if not (text or buttons):
            raise JourneyError("empty_expectation")
        if mode == "callback" and (action != "click" or buttons):
            raise JourneyError("invalid_callback_expectation")
        result.append(Step(action, value, mode, tuple(text), tuple(buttons)))
    if result[0].action != "send" or result[0].mode not in ("new", "either"):
        raise JourneyError("first_step_requires_new_response")
    return result


class Journey:
    def __init__(self, client, bot, reply_type, inline_type, answer_type, poll_interval=1.0):
        self.client = client
        self.bot = bot
        self.reply_type = reply_type
        self.inline_type = inline_type
        self.answer_type = answer_type
        self.poll_interval = poll_interval
        self.last = None
        self.stage = "preflight"
        self.action_attempted = False
        self.ack = "not_attempted"

    def is_bot_message(self, message):
        return bool(message and not getattr(message, "out", False)
                    and getattr(message, "sender_id", None) == self.bot.id
                    and getattr(message, "id", None))

    async def read_current(self):
        if self.last is None:
            return None
        message = await self.client.get_messages(self.bot, ids=self.last.message_id)
        if not self.is_bot_message(message) or View.from_message(message) != self.last:
            raise JourneyError("previous_screen_changed_or_missing")
        return message

    def select_button(self, message, label):
        if message is None:
            raise JourneyError("no_current_screen")
        matches = [b for row in (message.buttons or []) for b in row if b.text == label]
        if len(matches) != 1:
            raise JourneyError("button_missing_or_ambiguous")
        if not isinstance(matches[0].button.type, (self.reply_type, self.inline_type)):
            raise JourneyError("unsupported_button_type")
        return matches[0]

    async def step(self, step, timeout):
        self.stage = "preflight"
        self.action_attempted = False
        self.ack = "not_attempted"
        async with asyncio.timeout(timeout):
            previous = await self.read_current()
            target = self.select_button(previous, step.value) if step.action == "click" else None
            if step.mode == "callback" and not isinstance(target.button.type, self.inline_type):
                raise JourneyError("callback_requires_inline_button")
            latest = await self.client.get_messages(self.bot, limit=1)
            floor = latest[0].id if latest else 0
            self.stage = "dispatch"
            self.action_attempted = True
            self.ack = "unknown"
            if target is None:
                result = await self.client.send_message(self.bot, step.value, parse_mode=None)
            else:
                result = await target.click()
            self.ack = "received" if result is not None else "unknown"
            if getattr(result, "out", False) and getattr(result, "id", None):
                floor = max(floor, result.id)
            self.stage = "observe"
            if step.mode == "callback":
                answer = getattr(result, "message", None)
                if (not isinstance(result, self.answer_type) or not isinstance(answer, str)
                        or not all(s in answer for s in step.text)):
                    raise JourneyError("callback_expectation_unmet")
                return "callback", View(self.last.message_id, answer, ())
            while True:
                if previous is not None and step.mode in ("either", "edit"):
                    current = await self.client.get_messages(self.bot, ids=previous.id)
                    if self.is_bot_message(current):
                        view = View.from_message(current)
                        if view != self.last and step.matches(view):
                            self.last = view
                            return "edit", view
                if step.mode in ("either", "new"):
                    async for message in self.client.iter_messages(
                        self.bot, min_id=floor, reverse=True
                    ):
                        if self.is_bot_message(message):
                            view = View.from_message(message)
                            if step.matches(view):
                                self.last = view
                                return "new", view
                await asyncio.sleep(self.poll_interval)


def positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("expected positive finite duration")
    return number


def emit(**fields):
    print(json.dumps(fields, ensure_ascii=False), flush=True)


async def run(args, steps):
    # Optional dependency is imported only by the live runner, never by CI.
    from telethon import TelegramClient
    from telethon.tl.types import ButtonTypeDefault, InlineButtonTypeCallback
    from telethon.tl.types.messages import BotCallbackAnswer

    required = ("SESSION", "ACTOR_ID", "BOT_ID", "BOT", "API_ID", "API_HASH")
    for name in required:
        if not os.environ.get("ACHBOT_E2E_" + name):
            raise JourneyError("missing_env_ACHBOT_E2E_" + name)
    session = Path(os.environ["ACHBOT_E2E_SESSION"])
    if (not session.is_absolute() or session.suffix != ".session"
            or not session.is_file() or session.is_symlink()):
        raise JourneyError("existing_private_session_required")
    if session.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        raise JourneyError("session_must_live_outside_checkout")
    if session.stat().st_mode & 0o077:
        raise JourneyError("session_permissions_not_private")
    os.umask(0o077)
    actor_id = int(os.environ["ACHBOT_E2E_ACTOR_ID"])
    bot_id = int(os.environ["ACHBOT_E2E_BOT_ID"])
    bot_name = os.environ["ACHBOT_E2E_BOT"]
    api_id = int(os.environ["ACHBOT_E2E_API_ID"])
    api_hash = os.environ["ACHBOT_E2E_API_HASH"]
    client = TelegramClient(
        str(session), api_id, api_hash,
        request_retries=0, connection_retries=0, auto_reconnect=False,
        flood_sleep_threshold=0, raise_last_call_error=True,
        receive_updates=False,
    )
    try:
        if not client.session.auth_key:
            raise JourneyError("authorized_session_required")
        async with asyncio.timeout(args.timeout):
            await client.connect()
            if not await client.is_user_authorized():
                raise JourneyError("authorized_session_required")
            actor = await client.get_me()
            if not actor or actor.bot or actor.id != actor_id:
                raise JourneyError("unexpected_test_actor")
            bot = await client.get_entity(bot_name)
            if not getattr(bot, "bot", False) or bot.id != bot_id:
                raise JourneyError("unexpected_test_bot")
        emit(status="connected", actor_id=actor_id, bot_id=bot_id)
        journey = Journey(client, bot, ButtonTypeDefault, InlineButtonTypeCallback,
                          BotCallbackAnswer, args.poll_interval)
        for number, step in enumerate(steps, 1):
            try:
                kind, view = await journey.step(step, args.timeout)
            except (Exception, asyncio.CancelledError) as exc:
                emit(status="stopped", step=number, action=step.action,
                     stage=journey.stage, acknowledgement=journey.ack,
                     effect="unverified" if journey.action_attempted else "not_attempted",
                     reason=str(exc) if isinstance(exc, JourneyError) else type(exc).__name__)
                return 1
            emit(status="matched", step=number, response=kind,
                 acknowledgement=journey.ack, message_id=view.message_id,
                 text_sha256=hashlib.sha256(view.text.encode()).hexdigest())
        emit(status="telegram_expectations_passed", steps=len(steps),
             backend_acceptance="not_checked_by_runner")
        return 0
    finally:
        await client.disconnect()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--timeout", type=positive, default=30.0)
    parser.add_argument("--poll-interval", type=positive, default=1.0)
    args = parser.parse_args()
    try:
        steps = load_steps(json.loads(args.scenario.read_text(encoding="utf-8")))
        if args.validate_only:
            emit(status="scenario_valid", steps=len(steps))
            return 0
        return asyncio.run(run(args, steps))
    except Exception as exc:
        emit(status="stopped", stage="setup",
             reason=str(exc) if isinstance(exc, JourneyError) else type(exc).__name__)
        return 1


if __name__ == "__main__":
    sys.exit(main())
