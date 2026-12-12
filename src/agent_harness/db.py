"""SQLite state store (WAL mode) with atomic turn leases.

Every multi-step change runs inside ``BEGIN IMMEDIATE`` so that two processes
(e.g. the orchestrator and a stdio MCP server spawned for an agent) can never
both take the same turn. Inside one process an ``asyncio.Lock`` keeps
coroutines that share the connection from interleaving statements.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from collections.abc import AsyncIterator, Callable, Collection
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

from .models import (
    HUMAN,
    Intent,
    Lease,
    LeaseMode,
    Message,
    MessageStatus,
    Thread,
    ThreadStatus,
)

SYSTEM = "harness"
"""Sender id for messages the harness writes itself."""

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS threads (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    base_ref    TEXT NOT NULL,
    base_sha    TEXT NOT NULL,
    status      TEXT NOT NULL,
    hop_count   INTEGER NOT NULL DEFAULT 0,
    max_hops    INTEGER NOT NULL,
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id   TEXT NOT NULL REFERENCES threads(id),
    turn        INTEGER NOT NULL,
    sender      TEXT NOT NULL,
    recipient   TEXT NOT NULL,
    intent      TEXT NOT NULL,
    payload     TEXT NOT NULL,
    branch      TEXT,
    artifacts   TEXT NOT NULL DEFAULT '[]',
    status      TEXT NOT NULL,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_pending ON messages(status, thread_id, id);

CREATE TABLE IF NOT EXISTS leases (
    thread_id   TEXT PRIMARY KEY REFERENCES threads(id),
    agent_id    TEXT NOT NULL,
    message_id  INTEGER NOT NULL REFERENCES messages(id),
    token       TEXT NOT NULL,
    turn        INTEGER NOT NULL,
    mode        TEXT NOT NULL,
    acquired_at REAL NOT NULL,
    expires_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_tokens (
    token_hash  TEXT PRIMARY KEY,
    agent_id    TEXT NOT NULL,
    created_at  REAL NOT NULL
);
"""


class TurnError(Exception):
    """Raised when a caller acts out of turn (no lease, wrong agent, stale token)."""


class NotFound(Exception):
    pass


def _thread(row: aiosqlite.Row) -> Thread:
    return Thread(**dict(row))


def _message(row: aiosqlite.Row) -> Message:
    d = dict(row)
    d["artifacts"] = json.loads(d["artifacts"])
    return Message(**d)


def _lease(row: aiosqlite.Row) -> Lease:
    return Lease(**dict(row))


class Database:
    def __init__(self, conn: aiosqlite.Connection, clock: Callable[[], float] = time.time):
        self._conn = conn
        self._lock = asyncio.Lock()
        self.clock = clock

    @classmethod
    async def open(cls, path: Path | str, clock: Callable[[], float] = time.time) -> Database:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(str(path), isolation_level=None)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA busy_timeout=5000")
        await conn.execute("PRAGMA foreign_keys=ON")
        db = cls(conn, clock)
        await db._migrate()
        return db

    async def close(self) -> None:
        await self._conn.close()

    async def _migrate(self) -> None:
        # executescript issues its own COMMIT, so it runs outside an explicit transaction.
        await self._conn.executescript(_SCHEMA)
        await self._conn.execute(
            "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )

    @asynccontextmanager
    async def tx(self) -> AsyncIterator[aiosqlite.Connection]:
        """A write transaction that takes SQLite's write lock up front."""
        async with self._lock:
            await self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                await self._conn.execute("ROLLBACK")
                raise
            else:
                await self._conn.execute("COMMIT")

    async def _one(self, sql: str, args: tuple = ()) -> aiosqlite.Row | None:
        async with self._lock, self._conn.execute(sql, args) as cur:
            return await cur.fetchone()

    async def _all(self, sql: str, args: tuple = ()) -> list[aiosqlite.Row]:
        async with self._lock, self._conn.execute(sql, args) as cur:
            return list(await cur.fetchall())

    # ---- threads -----------------------------------------------------------------

    async def create_thread(
        self, thread_id: str, title: str, base_ref: str, base_sha: str, max_hops: int
    ) -> Thread:
        now = self.clock()
        async with self.tx() as c:
            await c.execute(
                "INSERT INTO threads(id, title, base_ref, base_sha, status, hop_count, max_hops,"
                " created_at) VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
                (thread_id, title, base_ref, base_sha, ThreadStatus.ACTIVE, max_hops, now),
            )
        return await self.get_thread(thread_id)

    async def get_thread(self, thread_id: str) -> Thread:
        row = await self._one("SELECT * FROM threads WHERE id = ?", (thread_id,))
        if row is None:
            raise NotFound(f"no thread {thread_id!r}")
        return _thread(row)

    async def list_threads(self) -> list[Thread]:
        return [_thread(r) for r in await self._all("SELECT * FROM threads ORDER BY created_at")]

    # ---- messages ----------------------------------------------------------------

    async def history(self, thread_id: str, limit: int = 20) -> list[Message]:
        rows = await self._all(
            "SELECT * FROM (SELECT * FROM messages WHERE thread_id = ? ORDER BY id DESC LIMIT ?) ORDER BY id",
            (thread_id, limit),
        )
        return [_message(r) for r in rows]

    async def get_message(self, message_id: int) -> Message:
        row = await self._one("SELECT * FROM messages WHERE id = ?", (message_id,))
        if row is None:
            raise NotFound(f"no message {message_id}")
        return _message(row)

    @staticmethod
    async def _insert_message(
        c: aiosqlite.Connection,
        *,
        thread_id: str,
        turn: int,
        sender: str,
        recipient: str,
        intent: Intent,
        payload: str,
        branch: str | None,
        artifacts: list[str],
        status: MessageStatus,
        now: float,
    ) -> int:
        cur = await c.execute(
            "INSERT INTO messages(thread_id, turn, sender, recipient, intent, payload, branch,"
            " artifacts, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                thread_id,
                turn,
                sender,
                recipient,
                intent,
                payload,
                branch,
                json.dumps(artifacts),
                status,
                now,
            ),
        )
        assert cur.lastrowid is not None
        return cur.lastrowid

    @staticmethod
    def _route(recipient: str, intent: Intent) -> tuple[MessageStatus, ThreadStatus]:
        """The turn-routing rule (docs/turn-routing.md): the sender names who goes next."""
        if intent is Intent.ESCALATE:
            return MessageStatus.PROCESSED, ThreadStatus.PAUSED_HUMAN
        if recipient == HUMAN:
            if intent is Intent.ANSWER:
                return MessageStatus.PROCESSED, ThreadStatus.COMPLETED
            return MessageStatus.PROCESSED, ThreadStatus.PAUSED_HUMAN
        return MessageStatus.PENDING, ThreadStatus.ACTIVE

    async def post(
        self,
        *,
        thread_id: str,
        sender: str,
        recipient: str,
        intent: Intent,
        payload: str,
        branch: str | None = None,
        artifacts: list[str] | None = None,
        lease_token: str | None = None,
    ) -> tuple[Message, ThreadStatus]:
        """Append a message and route the thread.

        An agent may post only while it holds the thread's live lease; posting ends its
        turn. The human may post only when no live lease exists (start or resume).
        """
        now = self.clock()
        async with self.tx() as c:
            row = await (await c.execute("SELECT * FROM threads WHERE id = ?", (thread_id,))).fetchone()
            if row is None:
                raise NotFound(f"no thread {thread_id!r}")
            thread = _thread(row)
            lrow = await (
                await c.execute("SELECT * FROM leases WHERE thread_id = ?", (thread_id,))
            ).fetchone()
            lease = _lease(lrow) if lrow else None
            live = lease is not None and not lease.expired(now)

            if sender == HUMAN:
                if live:
                    raise TurnError(
                        f"{lease.agent_id} holds the turn in {thread_id}; wait or cancel it first"
                    )
                if thread.status is ThreadStatus.COMPLETED and intent is not Intent.DELEGATE:
                    raise TurnError(f"thread {thread_id} is completed")
                turn = thread.hop_count
            else:
                if not live or lease is None or lease.agent_id != sender:
                    raise TurnError(f"{sender} does not hold the turn in {thread_id}")
                if lease_token is not None and lease_token != lease.token:
                    raise TurnError("stale lease token: this turn was already closed or reassigned")
                turn = lease.turn
                await c.execute(
                    "UPDATE messages SET status = ? WHERE id = ?",
                    (MessageStatus.PROCESSED, lease.message_id),
                )
                await c.execute("DELETE FROM leases WHERE thread_id = ?", (thread_id,))

            msg_status, thread_status = self._route(recipient, intent)
            msg_id = await self._insert_message(
                c,
                thread_id=thread_id,
                turn=turn,
                sender=sender,
                recipient=recipient,
                intent=intent,
                payload=payload,
                branch=branch,
                artifacts=artifacts or [],
                status=msg_status,
                now=now,
            )
            await c.execute("UPDATE threads SET status = ? WHERE id = ?", (thread_status, thread_id))
        return await self.get_message(msg_id), thread_status

    async def pause(self, thread_id: str, reason: str) -> None:
        """Pause a thread for a human and drop any lease (used by guardrails and `cancel`)."""
        now = self.clock()
        async with self.tx() as c:
            await self._pause(c, thread_id, reason, now)

    async def _pause(self, c: aiosqlite.Connection, thread_id: str, reason: str, now: float) -> None:
        lrow = await (await c.execute("SELECT * FROM leases WHERE thread_id = ?", (thread_id,))).fetchone()
        turn = 0
        if lrow is not None:
            lease = _lease(lrow)
            turn = lease.turn
            await c.execute(
                "UPDATE messages SET status = ? WHERE id = ?",
                (MessageStatus.PROCESSED, lease.message_id),
            )
            await c.execute("DELETE FROM leases WHERE thread_id = ?", (thread_id,))
        # Pending messages are abandoned: the human decides what happens next.
        await c.execute(
            "UPDATE messages SET status = ? WHERE thread_id = ? AND status = ?",
            (MessageStatus.PROCESSED, thread_id, MessageStatus.PENDING),
        )
        await self._insert_message(
            c,
            thread_id=thread_id,
            turn=turn,
            sender=SYSTEM,
            recipient=HUMAN,
            intent=Intent.ESCALATE,
            payload=reason,
            branch=None,
            artifacts=[],
            status=MessageStatus.PROCESSED,
            now=now,
        )
        await c.execute("UPDATE threads SET status = ? WHERE id = ?", (ThreadStatus.PAUSED_HUMAN, thread_id))

    async def extend_hops(self, thread_id: str, extra: int) -> None:
        async with self.tx() as c:
            await c.execute("UPDATE threads SET max_hops = hop_count + ? WHERE id = ?", (extra, thread_id))

    async def set_status(self, thread_id: str, status: ThreadStatus) -> None:
        async with self.tx() as c:
            await c.execute("UPDATE threads SET status = ? WHERE id = ?", (status, thread_id))

    # ---- leases ------------------------------------------------------------------

    async def claim_next(
        self,
        *,
        mode_for: Callable[[str], LeaseMode | None],
        ttl_for: Callable[[str, LeaseMode], float],
        recipients: Collection[str] | None = None,
    ) -> tuple[Lease, Message] | None:
        """Atomically give the oldest pending turn to its recipient.

        ``mode_for(agent_id)`` returns the lease mode for a known agent, or None if the
        recipient is unknown (the thread is then paused). ``recipients`` limits claims to
        agents this caller can wake; others stay pending. Enforces ``max_hops``.
        Returns None when there is nothing to claim.
        """
        now = self.clock()
        async with self.tx() as c:
            sql = (
                "SELECT m.* FROM messages m JOIN threads t ON t.id = m.thread_id"
                " LEFT JOIN leases l ON l.thread_id = m.thread_id"
                " WHERE m.status = ? AND t.status = ? AND l.thread_id IS NULL"
            )
            args: list[object] = [MessageStatus.PENDING, ThreadStatus.ACTIVE]
            if recipients is not None:
                names = sorted(recipients)
                if not names:
                    return None
                sql += f" AND m.recipient IN ({','.join('?' * len(names))})"
                args += names
            row = await (await c.execute(sql + " ORDER BY m.id LIMIT 1", args)).fetchone()
            if row is None:
                return None
            msg = _message(row)
            trow = await (await c.execute("SELECT * FROM threads WHERE id = ?", (msg.thread_id,))).fetchone()
            thread = _thread(trow)

            mode = mode_for(msg.recipient)
            if mode is None:
                await self._pause(
                    c, thread.id, f"no adapter can wake {msg.recipient!r}; check harness.yaml", now
                )
                return None
            if thread.hop_count >= thread.max_hops:
                await self._pause(
                    c,
                    thread.id,
                    f"max_hops reached ({thread.max_hops}); approve to continue",
                    now,
                )
                return None

            turn = thread.hop_count + 1
            token = secrets.token_urlsafe(16)
            expires = now + ttl_for(msg.recipient, mode)
            await c.execute(
                "INSERT INTO leases(thread_id, agent_id, message_id, token, turn, mode,"
                " acquired_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (thread.id, msg.recipient, msg.id, token, turn, mode, now, expires),
            )
            await c.execute("UPDATE messages SET status = ? WHERE id = ?", (MessageStatus.CLAIMED, msg.id))
            await c.execute("UPDATE threads SET hop_count = ? WHERE id = ?", (turn, thread.id))
            lrow = await (
                await c.execute("SELECT * FROM leases WHERE thread_id = ?", (thread.id,))
            ).fetchone()
        return _lease(lrow), await self.get_message(msg.id)

    async def heartbeat(self, thread_id: str, token: str, ttl: float) -> bool:
        """Extend a live lease. False if the lease is gone, expired or reassigned."""
        now = self.clock()
        async with self.tx() as c:
            cur = await c.execute(
                "UPDATE leases SET expires_at = ? WHERE thread_id = ? AND token = ? AND expires_at > ?",
                (now + ttl, thread_id, token, now),
            )
            return cur.rowcount == 1

    async def get_lease(self, thread_id: str) -> Lease | None:
        row = await self._one("SELECT * FROM leases WHERE thread_id = ?", (thread_id,))
        return _lease(row) if row else None

    async def list_leases(self) -> list[Lease]:
        return [_lease(r) for r in await self._all("SELECT * FROM leases")]

    async def expire_leases(self) -> list[Lease]:
        """Pause every thread whose lease ran out. Returns the expired leases."""
        now = self.clock()
        expired: list[Lease] = []
        async with self.tx() as c:
            rows = await (await c.execute("SELECT * FROM leases WHERE expires_at <= ?", (now,))).fetchall()
            for r in rows:
                lease = _lease(r)
                expired.append(lease)
                what = "callback" if lease.mode is LeaseMode.ASYNC else "turn"
                await self._pause(
                    c,
                    lease.thread_id,
                    f"{lease.agent_id} {what} timed out on turn {lease.turn}; approve to resume",
                    now,
                )
        return expired

    # ---- agent tokens ------------------------------------------------------------

    async def add_token(self, agent_id: str, token_hash: str) -> None:
        async with self.tx() as c:
            await c.execute(
                "INSERT INTO agent_tokens(token_hash, agent_id, created_at) VALUES (?, ?, ?)",
                (token_hash, agent_id, self.clock()),
            )

    async def revoke_tokens(self, agent_id: str) -> int:
        async with self.tx() as c:
            cur = await c.execute("DELETE FROM agent_tokens WHERE agent_id = ?", (agent_id,))
            return cur.rowcount

    async def agent_for_token_hash(self, token_hash: str) -> str | None:
        row = await self._one("SELECT agent_id FROM agent_tokens WHERE token_hash = ?", (token_hash,))
        return row["agent_id"] if row else None
