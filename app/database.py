import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import time
from uuid import uuid4

from .config import Mode, Product
from .zpay_client import Payment

CHECK_INTERVAL = 60

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    mode TEXT NOT NULL CHECK (mode IN ('sandbox', 'live')),
    telegram_user_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL CHECK (chat_id = telegram_user_id),
    product_id TEXT NOT NULL,
    product_name TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents BETWEEN 200 AND 200000),
    download_url TEXT NOT NULL,
    payment_id TEXT,
    copy_paste TEXT,
    status TEXT NOT NULL CHECK (status IN ('creating', 'unknown', 'pending', 'paid', 'expired', 'failed')),
    created_at INTEGER NOT NULL,
    next_check_at INTEGER NOT NULL,
    delivery_attempts INTEGER NOT NULL DEFAULT 0,
    next_delivery_at INTEGER NOT NULL DEFAULT 0,
    delivered_at INTEGER,
    UNIQUE (mode, payment_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS orders_active_product
    ON orders (mode, telegram_user_id, product_id)
    WHERE status IN ('creating', 'unknown', 'pending', 'paid');
CREATE INDEX IF NOT EXISTS orders_due_check ON orders (mode, next_check_at)
    WHERE status IN ('creating', 'unknown', 'pending');
CREATE INDEX IF NOT EXISTS orders_due_delivery ON orders (mode, next_delivery_at)
    WHERE status = 'paid' AND delivered_at IS NULL;
CREATE INDEX IF NOT EXISTS orders_by_owner ON orders (mode, telegram_user_id, created_at DESC);
"""


class PaymentMismatch(ValueError):
    """O pagamento diverge do pedido identificado."""


@dataclass(frozen=True, slots=True)
class Order:
    id: str
    mode: Mode
    telegram_user_id: int
    chat_id: int
    product_id: str
    product_name: str
    amount_cents: int
    download_url: str
    payment_id: str | None
    copy_paste: str | None
    status: str
    created_at: int
    next_check_at: int
    delivery_attempts: int
    next_delivery_at: int
    delivered_at: int | None


class Database:
    def __init__(self, path: Path, mode: Mode):
        self.path = path
        self.mode = mode

    @contextmanager
    def connection(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=3, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            if write:
                connection.execute("BEGIN IMMEDIATE")
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(SCHEMA)

    def check(self) -> None:
        with self.connection() as connection:
            connection.execute("SELECT 1 FROM orders LIMIT 1").fetchone()

    def reserve_order(self, product: Product, user_id: int, chat_id: int) -> tuple[Order, bool]:
        now = int(time())
        with self.connection(write=True) as connection:
            existing = connection.execute(
                """
                SELECT * FROM orders WHERE mode = ? AND telegram_user_id = ? AND product_id = ?
                  AND status IN ('creating', 'unknown', 'pending', 'paid')
                """,
                (self.mode, user_id, product.id),
            ).fetchone()
            if existing:
                return Order(**existing), False

            order_id = uuid4().hex
            row = connection.execute(
                """
                INSERT INTO orders (
                    id, mode, telegram_user_id, chat_id, product_id, product_name,
                    amount_cents, download_url, status, created_at, next_check_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'creating', ?, ?)
                RETURNING *
                """,
                (
                    order_id, self.mode, user_id, chat_id, product.id, product.name,
                    product.price_cents, product.download_url, now, now + CHECK_INTERVAL,
                ),
            ).fetchone()
            return Order(**row), True

    def owned_order(self, order_id: str, user_id: int, chat_id: int) -> Order | None:
        with self.connection() as connection:
            row = connection.execute(
                "SELECT * FROM orders WHERE id = ? AND mode = ? AND telegram_user_id = ? AND chat_id = ?",
                (order_id, self.mode, user_id, chat_id),
            ).fetchone()
            return Order(**row) if row else None

    def recent_orders(self, user_id: int, chat_id: int) -> list[Order]:
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM orders WHERE mode = ? AND telegram_user_id = ? AND chat_id = ?
                ORDER BY created_at DESC, rowid DESC LIMIT 10
                """,
                (self.mode, user_id, chat_id),
            )
            return [Order(**row) for row in rows]

    def creation_failed(self, order_id: str, *, uncertain: bool) -> None:
        with self.connection(write=True) as connection:
            connection.execute(
                """
                UPDATE orders SET status = ? WHERE id = ? AND mode = ?
                  AND status IN ('creating', 'unknown') AND payment_id IS NULL
                """,
                ("unknown" if uncertain else "failed", order_id, self.mode),
            )

    def apply_payment(self, payment: Payment, *, order_id: str | None = None) -> Order | None:
        """Aplica uma confirmação e habilita a entrega na mesma transação."""
        with self.connection(write=True) as connection:
            by_payment = connection.execute(
                "SELECT * FROM orders WHERE mode = ? AND payment_id = ?",
                (self.mode, payment.id),
            ).fetchone()
            reference = order_id or payment.reference
            row = by_payment
            if row is None and reference:
                row = connection.execute(
                    "SELECT * FROM orders WHERE mode = ? AND id = ?", (self.mode, reference)
                ).fetchone()
            if row is None:
                return None
            if (
                (reference is not None and row["id"] != reference)
                or (payment.reference is not None and row["id"] != payment.reference)
                or (row["payment_id"] is not None and row["payment_id"] != payment.id)
                or row["amount_cents"] != payment.amount_cents
            ):
                raise PaymentMismatch("Pagamento incompatível com o pedido.")
            if row["status"] not in ("creating", "unknown", "pending"):
                return Order(**row)

            updated = connection.execute(
                """
                UPDATE orders SET payment_id = ?, status = ?,
                    copy_paste = CASE WHEN ? = 'pending' THEN COALESCE(?, copy_paste) END
                WHERE id = ? RETURNING *
                """,
                (payment.id, payment.status, payment.status, payment.copy_paste, row["id"]),
            ).fetchone()
            return Order(**updated)

    def claim_payment_check(self) -> Order | None:
        now = int(time())
        with self.connection(write=True) as connection:
            row = connection.execute(
                """
                UPDATE orders SET next_check_at = ?
                WHERE id = (
                    SELECT id FROM orders WHERE mode = ? AND next_check_at <= ?
                      AND status IN ('creating', 'unknown', 'pending')
                    ORDER BY next_check_at LIMIT 1
                )
                RETURNING *
                """,
                (now + CHECK_INTERVAL, self.mode, now),
            ).fetchone()
            return Order(**row) if row else None

    def claim_delivery(self) -> Order | None:
        now = int(time())
        with self.connection(write=True) as connection:
            row = connection.execute(
                """
                UPDATE orders SET next_delivery_at = ?, delivery_attempts = delivery_attempts + 1
                WHERE id = (
                    SELECT id FROM orders WHERE mode = ? AND status = 'paid'
                      AND delivered_at IS NULL AND next_delivery_at <= ?
                    ORDER BY next_delivery_at, created_at LIMIT 1
                )
                RETURNING *
                """,
                (now + 120, self.mode, now),
            ).fetchone()
            return Order(**row) if row else None

    def finish_delivery(self, order: Order, *, retry_in: int | None = None) -> None:
        now = int(time())
        with self.connection(write=True) as connection:
            connection.execute(
                """
                UPDATE orders SET delivered_at = ?, next_delivery_at = ?
                WHERE id = ? AND mode = ? AND status = 'paid'
                  AND delivered_at IS NULL AND delivery_attempts = ?
                """,
                (
                    now if retry_in is None else None, now + (retry_in or 0),
                    order.id, self.mode, order.delivery_attempts,
                ),
            )
