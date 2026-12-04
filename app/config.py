import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
WEBHOOK_PATH = "/webhook/zpay"
Mode = Literal["sandbox", "live"]


@dataclass(frozen=True, slots=True)
class Settings:
    telegram_token: str = field(repr=False)
    zpay_client_id: str = field(repr=False)
    zpay_client_secret: str = field(repr=False)
    webhook_secret: str = field(repr=False)
    mode: Mode
    sandbox_webhook_url: str
    database_path: Path
    host: str
    port: int


@dataclass(frozen=True, slots=True)
class Product:
    id: str
    name: str
    description: str
    price_cents: int
    download_url: str


def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value or any(char.isspace() for char in value):
        raise ValueError(f"Configure {name} no .env.")
    return value


def https_url(value: str) -> bool:
    if not value or any(char.isspace() or ord(char) < 32 for char in value):
        return False
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and parsed.username is None
        and not parsed.fragment
        and port != 0
    )


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    mode = os.getenv("ZPAY_MODE", "sandbox").strip()
    if mode not in ("sandbox", "live"):
        raise ValueError("ZPAY_MODE deve ser sandbox ou live.")
    sandbox_url = os.getenv("ZPAY_SANDBOX_WEBHOOK_URL", "").strip()
    if mode == "sandbox" and (
        not https_url(sandbox_url) or urlsplit(sandbox_url).path != WEBHOOK_PATH
    ):
        raise ValueError(f"Configure ZPAY_SANDBOX_WEBHOOK_URL com HTTPS e {WEBHOOK_PATH}.")
    path = os.getenv("DATABASE_PATH", "").strip() or f"database/orders-{mode}.sqlite3"
    port = os.getenv("PORT", "8000")
    if not port.isascii() or not port.isdecimal() or len(port) > 5 or not 1 <= int(port) <= 65535:
        raise ValueError("PORT deve ser um número entre 1 e 65535.")
    return Settings(
        telegram_token=required_env("TELEGRAM_BOT_TOKEN"),
        zpay_client_id=required_env("ZPAY_CLIENT_ID"),
        zpay_client_secret=required_env("ZPAY_CLIENT_SECRET"),
        webhook_secret=required_env("ZPAY_WEBHOOK_SECRET"),
        mode=mode,
        sandbox_webhook_url=sandbox_url,
        database_path=(ROOT / path).resolve(),
        host=os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1",
        port=int(port),
    )


def load_products(path: Path = ROOT / "app" / "products.json") -> dict[str, Product]:
    entries = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(entries, list) or not entries:
        raise ValueError("products.json precisa ter uma lista de produtos.")
    products = {}
    for index, row in enumerate(entries, start=1):
        try:
            product = Product(**row)
            if (
                not re.fullmatch(r"[a-z0-9-]{1,40}", product.id)
                or product.id in products
                or not 1 <= len(product.name.strip()) <= 60
                or not 1 <= len(product.description.strip()) <= 350
                or type(product.price_cents) is not int
                or not 200 <= product.price_cents <= 200_000
                or not https_url(product.download_url)
            ):
                raise ValueError
        except (AttributeError, TypeError, ValueError):
            raise ValueError(f"Produto inválido ou repetido na posição {index} de products.json.") from None
        products[product.id] = product
    return products
