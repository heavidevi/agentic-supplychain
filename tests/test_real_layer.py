"""Offline regression tests. Run from the merged repo: python -m unittest discover -s tests -p test_real_layer.py -v"""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from services.real import llm, live_data
from services.real.reference import reference_prices
from services.real.telegram import TelegramSeller
from services.real import human_seller as human


class Decisions(unittest.IsolatedAsyncioTestCase):
    async def test_valid_buyer_llm_never_sees_ceiling(self):
        with patch.object(llm, "decide_json", AsyncMock(return_value={"bid": 5.1, "reason": "Gradual increase."})) as call:
            decision = await llm.buyer_bid(100, 4, 8, 1, 6, 5.7)
        self.assertEqual(decision.price, 5.1)
        self.assertTrue(decision.used_llm)
        self.assertNotIn("5.7", str(call.await_args))

    async def test_buyer_invalid_llm_uses_original_strategy(self):
        for bad in (9.99, -1, True, float("nan"), "5"):
            with patch.object(llm, "decide_json", AsyncMock(return_value={"bid": bad, "reason": "wrong"})):
                decision = await llm.buyer_bid(100, 4, 8, 1, 6, 5.7, fallback_price=5.3)
            self.assertEqual(decision.price, 5.3)
            self.assertFalse(decision.used_llm)

    async def test_seller_floor_private_and_guarded(self):
        with patch.object(llm, "decide_json", AsyncMock(return_value={"price": 3.0})) as call:
            decision = await llm.seller_counter(4, 6, 4.55, 0.5, 1)
        self.assertEqual(decision.price, 5)
        self.assertFalse(decision.used_llm)
        self.assertNotIn("4.55", str(call.await_args))

    async def test_valid_seller_counter(self):
        with patch.object(llm, "decide_json", AsyncMock(return_value={"price": 5.5, "reason": "Flexible."})):
            decision = await llm.seller_counter(4, 6, 4.55, 0.5, 1)
        self.assertTrue(decision.used_llm)
        self.assertEqual(decision.price, 5.5)

    async def test_no_key(self):
        with patch.dict(os.environ, {"LLM_API_KEY": ""}):
            self.assertIsNone(await llm.decide_json("system", "user"))

    async def test_bad_json_fallback(self):
        response = httpx.Response(200, json={"choices": [{"message": {"content": "not JSON"}}]},
                                  request=httpx.Request("POST", "https://example.com"))
        client = AsyncMock()
        client.__aenter__.return_value.post.return_value = response
        with patch.dict(os.environ, {"LLM_API_KEY": "fake"}), patch("services.real.llm.httpx.AsyncClient", return_value=client):
            self.assertIsNone(await llm.decide_json("system", "user"))


class LiveData(unittest.IsolatedAsyncioTestCase):
    async def test_route(self):
        with patch.object(live_data, "_get", AsyncMock(return_value={"code": "Ok", "routes": [{"distance": 150000, "duration": 9000}]})):
            self.assertEqual(await live_data.route("Lahore", "Faisalabad"), {"km": 150, "hours": 2.5})

    async def test_unknown_city(self):
        self.assertIsNone(await live_data.route("Unknown", "Karachi"))

    async def test_weather(self):
        with patch.object(live_data, "_get", AsyncMock(return_value={"daily": {"precipitation_sum": [10, 10, 1]}})):
            self.assertEqual(await live_data.rain_risk("Lahore"), {"mm_3d": 21, "delay_days": 1})

    async def test_missing_weather_not_fake_zero(self):
        with patch.object(live_data, "_get", AsyncMock(return_value={"daily": {"precipitation_sum": [10, None, 1]}})):
            self.assertIsNone(await live_data.rain_risk("Lahore"))

    async def test_fx(self):
        with patch.object(live_data, "_get", AsyncMock(return_value={"result": "success", "rates": {"PKR": 280}})):
            self.assertEqual(await live_data.usd_pkr(), 280)

    async def test_api_failures(self):
        with patch.object(live_data, "_get", AsyncMock(side_effect=httpx.ConnectError("offline"))):
            self.assertIsNone(await live_data.route("Lahore", "Karachi"))
            self.assertIsNone(await live_data.rain_risk("Lahore"))
            self.assertIsNone(await live_data.usd_pkr())

    async def test_reference(self):
        rows = reference_prices()
        self.assertGreater(len(rows), 0)
        self.assertTrue(all(r["source_url"].startswith("https://") for r in rows))
        self.assertAlmostEqual(rows[0]["price_per_kg"], 4430 / 4.5359237, places=2)


class Telegram(unittest.IsolatedAsyncioTestCase):
    async def test_authorized_correlated_reply(self):
        bot = TelegramSeller(token="fake", chat_id=123, wait=0.5)
        bot.tg = AsyncMock(return_value={"message_id": 99})
        task = asyncio.create_task(bot.ask("Price?"))
        await asyncio.sleep(0)
        await bot.process_update({"message": {"chat": {"type": "private", "id": 567},
                                  "text": "9.99", "reply_to_message": {"message_id": 99}}})
        self.assertFalse(task.done())
        await bot.process_update({"message": {"chat": {"type": "private", "id": 123},
                                  "text": "9.99", "reply_to_message": {"message_id": 98}}})
        self.assertFalse(task.done())
        await bot.process_update({"message": {"chat": {"type": "private", "id": 123},
                                  "text": "5.10", "reply_to_message": {"message_id": 99}}})
        self.assertEqual(await task, "5.10")

    async def test_no_answer_times_out(self):
        bot = TelegramSeller(token="fake", chat_id=123, wait=0.01)
        bot.tg = AsyncMock(return_value={"message_id": 99})
        self.assertIsNone(await bot.ask("Price?"))
        self.assertIsNone(bot.pending)

    async def test_bad_numeric_input(self):
        for bad in ("NO", "-3", "hello 2", "0", "5.555", "NaN"):
            self.assertIsNone(human.number(bad))
        self.assertEqual(human.number("PKR 5.25"), 5.25)

    async def test_invite_probe_offer_and_confirm(self):
        human.SESS.clear()
        with patch.object(human.bot, "ask", AsyncMock(side_effect=["YES", "5.6", "5.6", "5.1"])), \
             patch.object(human.bot, "notify", AsyncMock()), patch.object(human, "emit", AsyncMock()):
            self.assertEqual((await human.handle({"type": "invite"}))["type"], "joined")
            p = await human.handle({"type": "rfq", "qty_kg": human.CAPACITY, "lot": "probe"})
            self.assertEqual(p["type"], "quote")
            q = await human.handle({"type": "rfq", "qty_kg": human.CAPACITY, "lot": "L1"})
            self.assertEqual(q["type"], "quote")
            r = await human.handle({"type": "offer", "session": q["session"], "lot": "L1", "price": 4.9})
            self.assertEqual(r["type"], "counter")
            bad = await human.handle({"type": "confirm", "session": q["session"], "lot": "L1", "price": 4.9})
            self.assertEqual(bad["type"], "reject")
            good = await human.handle({"type": "confirm", "session": q["session"], "lot": "L1", "price": 5.1})
            self.assertEqual(good["type"], "confirmed")
            repeat = await human.handle({"type": "confirm", "session": q["session"], "lot": "L1", "price": 5.1})
            self.assertEqual(good, repeat)

    async def test_human_rejection(self):
        human.SESS.clear()
        with patch.object(human.bot, "ask", AsyncMock(return_value=None)):
            outcome = await human.handle({"type": "rfq", "qty_kg": 100, "lot": "L1"})
        self.assertEqual(outcome["type"], "reject")


if __name__ == "__main__":
    unittest.main()
