import asyncio
import io
import logging
import re
import sqlite3
from dataclasses import replace
from html import escape
from time import time

import qrcode
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.error import Forbidden, RetryAfter, TelegramError
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, filters
from zpay import ZPayError

from .config import Product, Settings
from .database import Database, Order, PaymentMismatch
from .zpay_client import ZPayClient, creation_was_rejected

logger = logging.getLogger(__name__)
STATUS_LABELS = {
    "creating": "Criação em confirmação",
    "unknown": "Criação em confirmação",
    "pending": "Aguardando pagamento",
    "paid": "Pagamento confirmado",
    "expired": "Pagamento expirado",
    "failed": "Cobrança não concluída",
}
ORDER_ID = r"[a-f0-9]{32}"


def brl(cents: int) -> str:
    reais, fraction = divmod(cents, 100)
    return f"R$ {reais},{fraction:02d}"


def status_button(order: Order) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("Verificar status", callback_data=f"order:{order.id}")
    ]])


def qr_image(code: str) -> bytes:
    with io.BytesIO() as output:
        qrcode.make(code).save(output, format="PNG")
        return output.getvalue()


async def send_product(bot: Bot, order: Order) -> None:
    # A entrega automática e o reenvio pelo dono usam a mesma verificação.
    if order.status != "paid":
        raise ValueError("O pedido precisa estar pago para ser entregue.")
    await bot.send_message(
        chat_id=order.chat_id,
        text=f"Pagamento confirmado!\n{order.product_name}\nPedido {order.id}",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("Baixar produto", url=order.download_url)
        ]]),
        protect_content=True,
    )


class StoreBot:
    def __init__(self, products: dict[str, Product], database: Database, zpay: ZPayClient):
        self.products = products
        self.database = database
        self.zpay = zpay

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        products = list(self.products.values())
        for index in range(0, len(products), 8):
            page = products[index:index + 8]
            listing = "\n\n".join(
                f"{product.name} · {brl(product.price_cents)}\n{product.description}"
                for product in page
            )
            buttons = [
                [InlineKeyboardButton(product.name, callback_data=f"buy:{product.id}")]
                for product in page
            ]
            await update.effective_message.reply_text(
                f"Escolha um produto para gerar o Pix.\n\n{listing}",
                reply_markup=InlineKeyboardMarkup(buttons),
                disable_web_page_preview=True,
            )

    async def buy(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        chat = update.effective_chat
        if chat is None or chat.type != "private" or chat.id != query.from_user.id:
            await query.answer("Abra o bot em uma conversa privada.", show_alert=True)
            return
        product = self.products.get(query.data.removeprefix("buy:"))
        if product is None:
            await query.answer("Produto indisponível. Abra o catálogo com /start.", show_alert=True)
            return
        await query.answer()
        order, created = await asyncio.to_thread(
            self.database.reserve_order, product, query.from_user.id, chat.id
        )
        if created:
            await self.create_pix(order, query.from_user.full_name)
            order = await asyncio.to_thread(
                self.database.owned_order, order.id, query.from_user.id, chat.id
            )
        await self.show_order(query.message, context.bot, order, allow_resend=not created)

    async def create_pix(self, order: Order, payer_name: str) -> None:
        try:
            payment = await self.zpay.create(
                order.id, order.amount_cents, " ".join(payer_name.split())[:100] or "Cliente Telegram"
            )
            if payment.status == "paid":
                # A confirmação vem pelo webhook ou pela consulta autenticada.
                payment = replace(payment, status="pending", copy_paste=None)
            await asyncio.to_thread(self.database.apply_payment, payment, order_id=order.id)
        except ZPayError as error:
            logger.warning(
                "Criação Z.PAY falhou para o pedido %s (HTTP %s, resultado incerto: %s).",
                order.id, error.status, error.outcome_unknown,
            )
            await asyncio.to_thread(
                self.database.creation_failed, order.id, uncertain=not creation_was_rejected(error)
            )
        except ValueError:
            logger.error("A resposta de criação Z.PAY foi incompatível com o pedido %s.", order.id)
            await asyncio.to_thread(self.database.creation_failed, order.id, uncertain=True)

    async def order_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.effective_message
        user_id = update.effective_user.id
        chat_id = update.effective_chat.id
        if user_id != chat_id:
            return
        if not context.args:
            orders = await asyncio.to_thread(self.database.recent_orders, user_id, chat_id)
            if not orders:
                await message.reply_text("Você ainda não tem pedidos. Veja o catálogo com /start.")
                return
            buttons = [
                [InlineKeyboardButton(
                    f"{order.product_name} · {STATUS_LABELS[order.status]}",
                    callback_data=f"order:{order.id}",
                )]
                for order in orders
            ]
            await message.reply_text("Selecione um pedido.", reply_markup=InlineKeyboardMarkup(buttons))
            return
        if len(context.args) != 1 or not re.fullmatch(ORDER_ID, context.args[0]):
            await message.reply_text("Use /pedido ou /pedido seguido do ID completo.")
            return
        order = await asyncio.to_thread(self.database.owned_order, context.args[0], user_id, chat_id)
        if order is None:
            await message.reply_text("Pedido não encontrado.")
            return
        await self.show_order(message, context.bot, order)

    async def check_order(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        chat = update.effective_chat
        if chat is None or chat.type != "private" or chat.id != query.from_user.id:
            await query.answer("Abra o bot em uma conversa privada.", show_alert=True)
            return
        order = await asyncio.to_thread(
            self.database.owned_order, query.data.removeprefix("order:"), query.from_user.id, chat.id
        )
        if order is None:
            await query.answer("Pedido não encontrado.", show_alert=True)
            return
        await query.answer()
        await self.show_order(query.message, context.bot, order)

    async def show_order(
        self, message: Message, bot: Bot, order: Order, *, allow_resend: bool = True
    ) -> None:
        if order.status == "paid" and order.delivered_at is not None and allow_resend:
            await send_product(bot, order)
            return

        details = (
            f"{escape(order.product_name)} · {brl(order.amount_cents)}\n"
            f"{STATUS_LABELS[order.status]}\nPedido <code>{order.id}</code>"
        )
        if order.mode == "sandbox":
            details += "\nModo teste. Nenhum valor será cobrado."
            if order.payment_id:
                details += f"\nID Z.PAY <code>{order.payment_id}</code>"
        if order.status == "pending" and order.copy_paste:
            qr = await asyncio.to_thread(qr_image, order.copy_paste)
            await message.reply_photo(
                photo=qr, filename="pix.png", caption=f"Pix · {brl(order.amount_cents)}",
                protect_content=True,
            )
            details += f"\n\nPix copia e cola\n<code>{escape(order.copy_paste)}</code>"
        elif order.status == "paid":
            details += "\nO link será enviado nesta conversa."
        elif order.status in ("expired", "failed"):
            details += "\nUse /start para gerar um novo pedido."
        await message.reply_text(
            details, parse_mode="HTML", reply_markup=status_button(order), protect_content=True
        )


async def telegram_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    # Exceções de transporte podem conter informações de requisição.
    logger.error("Falha ao processar atualização do Telegram (%s).", type(context.error).__name__)


def create_telegram_application(
    settings: Settings, products: dict[str, Product], database: Database, zpay: ZPayClient
) -> Application:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    application = Application.builder().token(settings.telegram_token).concurrent_updates(8).build()
    store = StoreBot(products, database, zpay)
    application.add_handler(CommandHandler("start", store.start, filters.ChatType.PRIVATE))
    application.add_handler(CommandHandler("pedido", store.order_command, filters.ChatType.PRIVATE))
    application.add_handler(CallbackQueryHandler(store.buy, pattern=r"\Abuy:[a-z0-9-]{1,40}\Z"))
    application.add_handler(CallbackQueryHandler(store.check_order, pattern=rf"\Aorder:{ORDER_ID}\Z"))
    application.add_error_handler(telegram_error)
    return application


async def reconcile_payments(database: Database, zpay: ZPayClient) -> None:
    while True:
        delay = 3
        try:
            order = await asyncio.to_thread(database.claim_payment_check)
            if order:
                await reconcile_order(database, zpay, order)
        except ZPayError as error:
            logger.warning("Falha na consulta Z.PAY (HTTP %s).", error.status)
            if error.status == 429:
                retry_after = error.retry_after or ""
                delay = int(retry_after) if re.fullmatch(r"[0-9]{1,6}", retry_after) else 60
        except (sqlite3.Error, ValueError) as error:
            logger.error("Reconciliação interrompida nesta tentativa (%s).", type(error).__name__)
        await asyncio.sleep(max(3, delay))


async def reconcile_order(database: Database, zpay: ZPayClient, order: Order) -> None:
    try:
        payment = await zpay.get(order.payment_id or order.id)
    except ZPayError as error:
        if error.status == 404 and order.payment_id is None:
            # Uma consulta por referência encerra a incerteza após a janela de criação.
            if time() - order.created_at >= 600:
                await asyncio.to_thread(database.creation_failed, order.id, uncertain=False)
            return
        raise
    if order.payment_id and order.payment_id != payment.id:
        raise PaymentMismatch("O ID consultado diverge da resposta.")
    await asyncio.to_thread(database.apply_payment, payment, order_id=order.id)


async def deliver_orders(database: Database, bot: Bot) -> None:
    while True:
        try:
            order = await asyncio.to_thread(database.claim_delivery)
            if order is None:
                await asyncio.sleep(2)
                continue
            delay = None
            try:
                async with asyncio.timeout(30):
                    await send_product(bot, order)
            except RetryAfter as error:
                seconds = error.retry_after
                if not isinstance(seconds, int):
                    seconds = seconds.total_seconds()
                delay = max(2, int(seconds) + 1)
            except Forbidden:
                delay = 21600
            except (TelegramError, TimeoutError):
                delay = min(3600, 5 * 2 ** min(order.delivery_attempts, 10))
            await asyncio.to_thread(database.finish_delivery, order, retry_in=delay)
            if delay:
                logger.warning("Entrega do pedido %s agendada para nova tentativa.", order.id)
            await asyncio.sleep(0.15)
        except sqlite3.Error:
            logger.error("Banco temporariamente indisponível para a entrega.")
            await asyncio.sleep(2)
