import asyncio
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal

from zpay import ZPay, ZPayError

from .config import Mode, Settings

PaymentStatus = Literal["pending", "paid", "expired", "failed"]
PAYMENT_STATUSES = ("pending", "paid", "expired", "failed")


@dataclass(frozen=True, slots=True)
class Payment:
    id: str
    status: PaymentStatus
    amount_cents: int
    reference: str | None = None
    copy_paste: str | None = None


def parse_payment(
    data: dict,
    mode: Mode,
    *,
    id_field: str = "paymentId",
    creation_amount: int | None = None,
) -> Payment:
    """Normaliza as respostas sem perder a precisão dos centavos."""
    payment_id = data.get(id_field)
    status = data.get("status")
    if not isinstance(payment_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,120}", payment_id):
        raise ValueError("ID de pagamento inválido.")
    if payment_id.startswith("sbx_") != (mode == "sandbox"):
        raise ValueError("Pagamento recebido de outro ambiente.")
    default_method = "pix" if creation_amount is not None else None
    if status not in PAYMENT_STATUSES or data.get("paymentMethod", default_method) != "pix":
        raise ValueError("Estado ou método de pagamento inválido.")

    amount = data.get("amount")
    try:
        if amount is None and creation_amount is not None:
            # A criação no sandbox pode omitir o valor na resposta.
            value = Decimal(creation_amount).scaleb(-2)
        else:
            value = Decimal(str(amount))
        if not value.is_finite() or not 2 <= value <= 2000:
            raise ValueError("Valor Pix inválido.")
        cents = int(value * 100)
        if value != Decimal(cents).scaleb(-2):
            raise ValueError("Valor Pix inválido.")
    except InvalidOperation:
        raise ValueError("Valor Pix inválido.") from None

    reference = data.get("idempotencyKey")
    if reference is not None and (
        not isinstance(reference, str) or len(reference) > 120 or not reference
    ):
        raise ValueError("Referência de pagamento inválida.")
    pix = data.get("pix")
    code = data.get("copyPaste") or (pix.get("copyPaste") if isinstance(pix, dict) else None)
    if not isinstance(code, str) or not code.isprintable() or len(code.encode("utf-8")) > 1500:
        code = None
    return Payment(payment_id, status, int(cents), reference, code)


class ZPayClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        base_url = "https://zpaysolution.com/api/v1"
        if settings.mode == "sandbox":
            base_url += "/sandbox"
        self.sdk = ZPay(
            settings.zpay_client_id, settings.zpay_client_secret, base_url=base_url, timeout=10
        )

    async def create(self, reference: str, amount_cents: int, payer_name: str) -> Payment:
        payload = {
            "amount": amount_cents / 100,
            "payerName": payer_name,
            "description": f"Loja Telegram {reference}",
            "idempotencyKey": reference,
        }
        if self.settings.mode == "sandbox":
            payload["webhookUrl"] = self.settings.sandbox_webhook_url
        data = await asyncio.to_thread(self.sdk.payments.create, payload)
        if self.settings.mode == "live" and "amount" not in data:
            raise ValueError("A criação real do Pix não informou o valor.")
        return parse_payment(data, self.settings.mode, creation_amount=amount_cents)

    async def get(self, identifier: str) -> Payment:
        data = await asyncio.to_thread(self.sdk.payments.get, identifier)
        return parse_payment(data, self.settings.mode)


def creation_was_rejected(error: ZPayError) -> bool:
    """Só declara falha imediata quando o erro descarta a criação."""
    return not error.outcome_unknown and error.status in (400, 401, 403, 422, 429)
