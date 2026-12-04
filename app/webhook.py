import asyncio
import hmac
import json
import logging
import re
import sqlite3
from contextlib import asynccontextmanager
from decimal import Decimal
from time import time

from fastapi import FastAPI, HTTPException, Request, Response
from telegram.error import TelegramError

from .bot import create_telegram_application, deliver_orders, reconcile_payments
from .config import WEBHOOK_PATH, Settings, load_products, load_settings
from .database import Database, PaymentMismatch
from .zpay_client import ZPayClient, parse_payment

logger = logging.getLogger(__name__)
MAX_BODY_BYTES = 64 * 1024
MAX_CLOCK_SKEW = 300
EVENT_STATES = {
    "payment.created": "pending",
    "payment.paid": "paid",
    "payment.expired": "expired",
    "payment.failed": "failed",
}


def create_app(settings: Settings | None = None, *, start_telegram: bool = True) -> FastAPI:
    settings = settings or load_settings()
    database = Database(settings.database_path, settings.mode)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await asyncio.to_thread(database.initialize)
        products = load_products()
        if not start_telegram:
            yield
            return

        zpay = ZPayClient(settings)
        try:
            telegram = create_telegram_application(settings, products, database, zpay)
            async with telegram:
                await telegram.start()
                try:
                    await telegram.updater.start_polling(
                        allowed_updates=["message", "callback_query"], bootstrap_retries=0
                    )
                    workers = [
                        asyncio.create_task(reconcile_payments(database, zpay)),
                        asyncio.create_task(deliver_orders(database, telegram.bot)),
                    ]
                    app.state.workers = workers
                    try:
                        yield
                    finally:
                        for worker in workers:
                            worker.cancel()
                        await asyncio.gather(*workers, return_exceptions=True)
                finally:
                    if telegram.updater.running:
                        await telegram.updater.stop()
                    await telegram.stop()
        except TelegramError:
            raise RuntimeError("Falha na conexão com o Telegram. Verifique o token e a rede.") from None

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz")
    async def health(request: Request):
        try:
            await asyncio.to_thread(database.check)
        except sqlite3.Error:
            raise HTTPException(503, "Banco indisponível.") from None
        if any(worker.done() for worker in getattr(request.app.state, "workers", ())):
            raise HTTPException(503, "Processamento em segundo plano indisponível.")
        return {"status": "ok"}

    @app.post(WEBHOOK_PATH, status_code=204)
    async def receive_zpay(request: Request) -> Response:
        payload = await authenticated_payload(request, settings.webhook_secret)
        event = payload.get("event")
        if not isinstance(event, str) or request.headers.getlist("x-zpay-event") != [event]:
            raise HTTPException(400, "Evento inválido.")

        sandbox_header = request.headers.get("x-zpay-sandbox")
        live_mode = payload.get("livemode")
        if settings.mode == "sandbox":
            if not event.startswith("sandbox.") or sandbox_header != "1" or live_mode is not False:
                raise HTTPException(403, "Evento de outro ambiente.")
            event = event.removeprefix("sandbox.")
        elif event.startswith("sandbox.") or sandbox_header == "1" or live_mode is False:
            raise HTTPException(403, "Evento de outro ambiente.")

        expected_status = EVENT_STATES.get(event)
        if expected_status is None:
            return Response(status_code=204)
        data = payload.get("data")
        if not isinstance(data, dict) or data.get("status") != expected_status:
            raise HTTPException(422, "Status do pagamento inválido.")
        if data.get("paymentMethod") != "pix":
            return Response(status_code=204)

        try:
            payment = parse_payment(data, settings.mode, id_field="id")
            await asyncio.to_thread(database.apply_payment, payment)
        except PaymentMismatch:
            logger.warning("Webhook Z.PAY com pagamento incompatível com o pedido.")
            raise HTTPException(409, "Pagamento incompatível.") from None
        except ValueError:
            raise HTTPException(422, "Dados do pagamento inválidos.") from None
        except sqlite3.Error:
            logger.warning("Banco indisponível ao processar webhook da Z.PAY.")
            raise HTTPException(503, "Tente novamente.") from None
        return Response(status_code=204)

    return app


async def authenticated_payload(request: Request, secret: str) -> dict:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Use application/json.")

    timestamps = request.headers.getlist("x-zpay-timestamp")
    signatures = request.headers.getlist("x-zpay-signature")
    if (
        len(timestamps) != 1 or not re.fullmatch(r"[0-9]{1,12}", timestamps[0])
        or len(signatures) != 1 or not re.fullmatch(r"[0-9a-fA-F]{64}", signatures[0])
    ):
        raise HTTPException(401, "Assinatura inválida.")
    timestamp = timestamps[0]
    if abs(time() - int(timestamp)) > MAX_CLOCK_SKEW:
        raise HTTPException(401, "Assinatura fora da janela de validade.")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY_BYTES:
            raise HTTPException(413, "Corpo do evento muito grande.")
        body.extend(chunk)
    expected = hmac.digest(secret.encode(), timestamp.encode("ascii") + b"." + body, "sha256")
    if not hmac.compare_digest(expected, bytes.fromhex(signatures[0])):
        raise HTTPException(401, "Assinatura inválida.")

    try:
        payload = json.loads(body, parse_float=Decimal)
    except (ValueError, RecursionError):
        raise HTTPException(400, "JSON inválido.") from None
    if not isinstance(payload, dict):
        raise HTTPException(400, "JSON inválido.")
    return payload
