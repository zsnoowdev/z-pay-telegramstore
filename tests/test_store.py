import asyncio
import hmac
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from zpay import ZPay, ZPayError

from app.bot import StoreBot, reconcile_order, send_product
from app.config import Settings, load_products
from app.database import Database
from app.webhook import create_app
from app.zpay_client import Payment, ZPayClient


class StoreTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.settings = Settings(
            telegram_token="test-token",
            zpay_client_id="test-id",
            zpay_client_secret="test-secret",
            webhook_secret="test-webhook-secret",
            mode="sandbox",
            sandbox_webhook_url="https://example.test/webhook/zpay",
            database_path=Path(temporary.name) / "orders.sqlite3",
            host="127.0.0.1",
            port=8000,
        )
        self.products = load_products()
        self.product = self.products["pack-figurinhas"]
        self.database = Database(self.settings.database_path, "sandbox")
        self.client = self.enterContext(
            TestClient(create_app(self.settings, start_telegram=False))
        )
        self.order, _ = self.database.reserve_order(self.product, 123, 123)

    def event(self, suffix="paid", status="paid", **fields):
        data = {
            "id": "sbx_charge",
            "status": status,
            "amount": 9.9,
            "paymentMethod": "pix",
            "idempotencyKey": self.order.id,
        }
        return {
            "event": f"sandbox.payment.{suffix}",
            "livemode": False,
            "data": data | fields,
        }

    def post_event(self, event, *, secret=None, timestamp=None, alter_body=False):
        body = json.dumps(event, indent=2).encode()
        timestamp = str(int(time()) if timestamp is None else timestamp)
        signature = hmac.digest(
            (secret or self.settings.webhook_secret).encode(),
            timestamp.encode() + b"." + body,
            "sha256",
        ).hex()
        if alter_body:
            body += b"\n"
        return self.client.post(
            "/webhook/zpay",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-ZPAY-Event": event["event"],
                "X-ZPAY-Timestamp": timestamp,
                "X-ZPAY-Signature": signature,
                "X-ZPAY-Sandbox": "1",
            },
        )

    def owned(self):
        return self.database.owned_order(self.order.id, 123, 123)

    def test_webhook_validates_signature_raw_body_and_clock(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.post_event(self.event(), secret="wrong").status_code, 401)
        self.assertEqual(self.post_event(self.event(), alter_body=True).status_code, 401)
        self.assertEqual(
            self.post_event(self.event(), timestamp=int(time()) - 360).status_code, 401
        )
        self.assertEqual(self.owned().status, "creating")

    def test_paid_before_creation_response_and_duplicate_delivers_once(self):
        self.assertEqual(self.post_event(self.event()).status_code, 204)
        self.database.apply_payment(
            Payment("sbx_charge", "pending", 990, self.order.id, "ZPAYSANDBOX"),
            order_id=self.order.id,
        )
        self.assertEqual(self.post_event(self.event()).status_code, 204)

        worker_database = Database(self.settings.database_path, "sandbox")
        order = worker_database.claim_delivery()
        self.assertIsNotNone(order)
        self.assertEqual(order.status, "paid")
        self.assertIsNone(self.database.claim_delivery())

        bot = AsyncMock()
        asyncio.run(send_product(bot, order))
        bot.send_message.assert_awaited_once()
        arguments = bot.send_message.await_args.kwargs
        self.assertEqual(arguments["chat_id"], 123)
        self.assertEqual(
            arguments["reply_markup"].inline_keyboard[0][0].url, self.product.download_url
        )
        worker_database.finish_delivery(order)
        self.assertIsNotNone(self.owned().delivered_at)
        self.assertIsNone(self.database.claim_delivery())

    def test_pending_and_expired_do_not_deliver(self):
        event = self.event("created", "pending", pix={"copyPaste": "ZPAYSANDBOX"})
        self.assertEqual(self.post_event(event).status_code, 204)
        self.assertEqual(self.owned().copy_paste, "ZPAYSANDBOX")
        self.assertIsNone(self.database.claim_delivery())
        expiration = self.event("expired", "expired")
        self.assertEqual(self.post_event(expiration).status_code, 204)
        self.assertEqual(self.post_event(event).status_code, 204)
        self.assertEqual(self.owned().status, "expired")
        self.assertIsNone(self.database.claim_delivery())
        bot = AsyncMock()
        with self.assertRaises(ValueError):
            asyncio.run(send_product(bot, self.owned()))
        bot.send_message.assert_not_awaited()

    def test_wrong_amount_unknown_reference_and_live_event_do_not_deliver(self):
        self.assertEqual(self.post_event(self.event(amount=9.91)).status_code, 409)
        self.assertEqual(
            self.post_event(self.event(idempotencyKey="unrelated")).status_code, 204
        )
        live_event = self.event() | {"event": "payment.paid", "livemode": True}
        self.assertEqual(self.post_event(live_event).status_code, 403)
        self.assertIsNone(self.database.claim_delivery())

    def test_checkout_sends_qr_and_copy_paste_after_saving_payment(self):
        payer = SimpleNamespace(id=456, full_name="Cliente de Teste")
        message = AsyncMock()
        query = SimpleNamespace(
            from_user=payer, message=message, answer=AsyncMock(),
            data=f"buy:{self.product.id}",
        )
        update = SimpleNamespace(
            callback_query=query, effective_chat=SimpleNamespace(type="private", id=payer.id)
        )
        context = SimpleNamespace(bot=AsyncMock())
        zpay = AsyncMock()
        zpay.create.return_value = Payment("sbx_pix", "pending", 990, copy_paste="ZPAYSANDBOX123")
        store = StoreBot(self.products, self.database, zpay)

        asyncio.run(store.buy(update, context))

        order = self.database.recent_orders(payer.id, payer.id)[0]
        self.assertEqual((order.status, order.payment_id), ("pending", "sbx_pix"))
        zpay.create.assert_awaited_once_with(order.id, 990, "Cliente de Teste")
        self.assertTrue(message.reply_photo.await_args.kwargs["photo"].startswith(b"\x89PNG"))
        self.assertIn("<code>ZPAYSANDBOX123</code>", message.reply_text.await_args.args[0])
        context.bot.send_message.assert_not_awaited()

    def test_live_paid_webhook_matches_saved_payment_id(self):
        live_settings = replace(self.settings, mode="live")
        live_database = Database(live_settings.database_path, "live")
        order, _ = live_database.reserve_order(self.product, 123, 123)
        live_database.apply_payment(
            Payment("live_pix", "pending", 990), order_id=order.id
        )
        event = self.event(id="live_pix", idempotencyKey=None) | {
            "event": "payment.paid", "livemode": True,
        }
        body = json.dumps(event).encode()
        timestamp = str(int(time()))
        signature = hmac.digest(
            live_settings.webhook_secret.encode(), timestamp.encode() + b"." + body, "sha256"
        ).hex()
        with TestClient(create_app(live_settings, start_telegram=False)) as client:
            response = client.post(
                "/webhook/zpay", content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-ZPAY-Timestamp": timestamp,
                    "X-ZPAY-Signature": signature,
                    "X-ZPAY-Event": "payment.paid",
                },
            )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(live_database.claim_delivery().id, order.id)
        self.assertIsNone(self.database.claim_delivery())

    def test_two_concurrent_clicks_reserve_one_order(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.database.reserve_order, self.product, 456, 456) for _ in range(2)]
        results = [future.result() for future in futures]
        self.assertEqual(sum(created for _, created in results), 1)
        self.assertEqual(results[0][0].id, results[1][0].id)

    def test_callback_cannot_read_another_users_order(self):
        self.assertEqual(self.post_event(self.event()).status_code, 204)
        self.assertIsNone(self.database.owned_order(self.order.id, 456, 456))
        query = SimpleNamespace(
            data=f"order:{self.order.id}",
            from_user=SimpleNamespace(id=456),
            answer=AsyncMock(),
            message=AsyncMock(),
        )
        update = SimpleNamespace(
            callback_query=query, effective_chat=SimpleNamespace(type="private", id=456)
        )
        context = SimpleNamespace(bot=AsyncMock())
        store = StoreBot(self.products, self.database, ZPayClient(self.settings))
        asyncio.run(store.check_order(update, context))
        query.answer.assert_awaited_once_with("Pedido não encontrado.", show_alert=True)
        query.message.reply_text.assert_not_awaited()
        context.bot.send_message.assert_not_awaited()

    def test_sdk_payload_and_unknown_creation_recovery(self):
        requests = []

        def transport(method, url, headers, payload, timeout):
            requests.append((method, url, payload))
            if method == "POST":
                raise TimeoutError()
            response = {
                "paymentId": "sbx_recovered",
                "status": "paid",
                "paymentMethod": "pix",
                "amount": 9.9,
                "idempotencyKey": self.order.id,
            }
            return 200, {}, json.dumps(response).encode()

        zpay = ZPayClient(self.settings)
        zpay.sdk = ZPay(
            "test-id", "test-secret", base_url="https://example.test/api/v1/sandbox",
            transport=transport,
        )
        store = StoreBot(self.products, self.database, zpay)
        asyncio.run(store.create_pix(self.order, "Cliente Teste"))
        self.assertEqual(self.owned().status, "unknown")
        asyncio.run(reconcile_order(self.database, zpay, self.owned()))
        self.assertEqual(self.owned().status, "paid")
        self.assertEqual(len(requests), 2)
        payload = json.loads(requests[0][2])
        self.assertEqual(payload["amount"], 9.9)
        self.assertEqual(payload["payerName"], "Cliente Teste")
        self.assertEqual(payload["idempotencyKey"], self.order.id)
        self.assertEqual(payload["webhookUrl"], self.settings.sandbox_webhook_url)
        self.assertIn(self.order.id, payload["description"])
        self.assertEqual(requests[1][:2], ("GET", f"https://example.test/api/v1/sandbox/payments/{self.order.id}"))

    def test_failed_create_is_rejected_without_delivery(self):
        zpay = AsyncMock()
        zpay.create.side_effect = ZPayError("Invalid request", status=400)
        store = StoreBot(self.products, self.database, zpay)
        asyncio.run(store.create_pix(self.order, "Cliente Teste"))
        self.assertEqual(self.owned().status, "failed")
        self.assertIsNone(self.database.claim_delivery())
