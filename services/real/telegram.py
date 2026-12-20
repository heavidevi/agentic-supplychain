"""Single authorized private-chat seller; replies serialized and correlated."""
import asyncio
import logging
import os

import httpx

log = logging.getLogger(__name__)


class TelegramSeller:
    def __init__(self, token=None, chat_id=None, wait=120):
        self.token = token if token is not None else os.getenv("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = chat_id
        if self.chat_id is None and os.getenv("HUMAN_CHAT_ID"):
            self.chat_id = int(os.environ["HUMAN_CHAT_ID"])
        self.wait = wait
        self.lock = asyncio.Lock()
        self.pending = None
        self.task = None

    async def tg(self, method, **params):
        async with httpx.AsyncClient(timeout=40 if method == "getUpdates" else 10) as c:
            r = await c.post(f"https://api.telegram.org/bot{self.token}/{method}", json=params)
            r.raise_for_status()
            payload = r.json()
            if not payload.get("ok"):
                raise ValueError("Telegram API request failed")
            return payload["result"]

    async def process_update(self, update):
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        text = str(message.get("text") or "").strip()
        if chat.get("type") != "private" or not text:
            return
        cid = chat.get("id")
        if self.chat_id is None and text.split()[0].split("@")[0].lower() == "/start":
            self.chat_id = cid
            await self.notify("You are registered as the live seller. Reply to each negotiation message.")
            return
        if cid != self.chat_id:
            return
        if self.pending is not None:
            prompt_id, future = self.pending
            # ForceReply ensures an old answer cannot be applied to a new RFQ.
            reply_id = (message.get("reply_to_message") or {}).get("message_id")
            if reply_id == prompt_id and not future.done():
                future.set_result(text)

    async def poll(self):
        offset = None
        while True:
            try:
                params = {"timeout": 25, "allowed_updates": ["message"]}
                if offset is not None:
                    params["offset"] = offset
                for update in await self.tg("getUpdates", **params):
                    offset = update["update_id"] + 1
                    await self.process_update(update)
            except asyncio.CancelledError:
                raise
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                log.warning("Telegram polling failed; retrying")
                await asyncio.sleep(3)

    async def start(self):
        if self.token and not self.task:
            self.task = asyncio.create_task(self.poll())

    async def close(self):
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
            self.task = None

    async def ask(self, text):
        if not self.token or self.chat_id is None:
            return None
        # Do not queue additional human negotiations behind a long timeout.
        if self.lock.locked():
            return None
        async with self.lock:
            future = asyncio.get_running_loop().create_future()
            try:
                sent = await self.tg("sendMessage", chat_id=self.chat_id, text=text,
                                     reply_markup={"force_reply": True, "selective": True})
                self.pending = (sent["message_id"], future)
                return await asyncio.wait_for(future, timeout=self.wait)
            except (httpx.HTTPError, ValueError, KeyError, TypeError, asyncio.TimeoutError):
                return None
            finally:
                self.pending = None

    async def notify(self, text):
        if not self.token or self.chat_id is None:
            return
        try:
            await self.tg("sendMessage", chat_id=self.chat_id, text=text)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            log.warning("Telegram notification failed")
