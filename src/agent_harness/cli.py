"""`harness` command line."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any, TypeVar

import typer
from rich.console import Console
from rich.live import Live
from rich.table import Table

from .bus import Bus, BusError
from .config import CONFIG_FILE, STATE_DIR, load_config
from .db import NotFound, TurnError
from .worktree import GitError, UnsafeCleanup

app = typer.Typer(help="Orchestrate AI agents that collaborate in git worktrees.", no_args_is_help=True)
token_app = typer.Typer(help="Manage bearer tokens for remote agents.", no_args_is_help=True)
app.add_typer(token_app, name="token")
console = Console()

T = TypeVar("T")
RepoOpt = Annotated[Path, typer.Option("--repo", help="Repository root.")]


def _run(repo: Path, fn: Callable[[Bus], Awaitable[T]]) -> T:
    async def main() -> T:
        bus = await Bus.open(repo.resolve(), load_config(repo))
        try:
            return await fn(bus)
        finally:
            await bus.close()

    try:
        return asyncio.run(main())
    except (BusError, TurnError, NotFound, GitError, UnsafeCleanup, ValueError) as e:
        console.print(f"[red]error:[/red] {e}")
        raise typer.Exit(1) from None


EXAMPLE = Path(__file__).with_name("harness.yaml.example")


@app.command()
def init(repo: RepoOpt = Path(".")) -> None:
    """Write harness.yaml and add .harness/ to .gitignore."""
    cfg = repo / CONFIG_FILE
    if cfg.exists():
        console.print(f"{cfg} already exists; left as is")
    else:
        cfg.write_text(EXAMPLE.read_text())
        console.print(f"wrote {cfg}")
    gi = repo / ".gitignore"
    lines = gi.read_text().splitlines() if gi.exists() else []
    if f"{STATE_DIR}/" not in lines and STATE_DIR not in lines:
        gi.write_text("\n".join([*lines, f"{STATE_DIR}/"]) + "\n")
        console.print(f"added {STATE_DIR}/ to .gitignore")


@app.command()
def send(
    to: Annotated[str, typer.Option("--to", help="Agent that takes the first turn.")],
    message: Annotated[str, typer.Option("--message", "-m")],
    title: Annotated[str | None, typer.Option()] = None,
    base_ref: Annotated[str | None, typer.Option("--base-ref")] = None,
    max_hops: Annotated[int | None, typer.Option("--max-hops")] = None,
    repo: RepoOpt = Path("."),
) -> None:
    """Start a thread and hand the first turn to an agent."""
    t = _run(
        repo,
        lambda b: b.start_thread(to=to, message=message, title=title, base_ref=base_ref, max_hops=max_hops),
    )
    console.print(f"started [bold]{t.id}[/bold] ({t.title}) from {t.base_ref} @ {t.base_sha[:10]}")


@app.command()
def approve(
    thread_id: str,
    message: Annotated[str, typer.Option("--message", "-m")] = "Approved. Continue.",
    to: Annotated[str | None, typer.Option("--to")] = None,
    repo: RepoOpt = Path("."),
) -> None:
    """Resume a paused or timed-out thread."""
    r = _run(repo, lambda b: b.approve(thread_id, to=to, message=message))
    console.print(f"resumed {thread_id}; next: {r['next']}")


@app.command()
def cancel(
    thread_id: str,
    reason: Annotated[str, typer.Option("--reason")] = "cancelled",
    repo: RepoOpt = Path("."),
) -> None:
    """Take the turn away from whoever holds it and pause the thread."""
    _run(repo, lambda b: b.escalate("human", thread_id, reason))
    console.print(f"paused {thread_id}")


@app.command()
def history(
    thread_id: str,
    limit: int = 20,
    as_json: Annotated[bool, typer.Option("--json")] = False,
    repo: RepoOpt = Path("."),
) -> None:
    """Show a thread's messages."""
    h = _run(repo, lambda b: b.history(thread_id, limit))
    if as_json:
        console.print_json(json.dumps(h))
        return
    t = h["thread"]
    console.print(
        f"[bold]{t['id']}[/bold] {t['title']}  status={t['status']}  hops={t['hop_count']}/{t['max_hops']}"
    )
    for m in h["messages"]:
        console.print(
            f"[cyan]#{m['id']} {m['sender']} → {m['recipient']}[/cyan] ({m['intent']}, {m['status']})"
        )
        console.print(m["payload"])


@app.command()
def diff(
    thread_id: str,
    agent: Annotated[str, typer.Option("--agent")],
    stat: bool = False,
    repo: RepoOpt = Path("."),
) -> None:
    """Show an agent's committed changes in a thread."""
    console.print(
        _run(repo, lambda b: b.inspect_diff(thread_id, agent, stat=stat)) or "(no changes)",
        markup=False,
        highlight=False,
    )


@app.command()
def cleanup(
    thread_id: str,
    force: Annotated[bool, typer.Option("--force", help="Discard uncommitted changes.")] = False,
    delete_branches: Annotated[bool, typer.Option("--delete-branches")] = False,
    repo: RepoOpt = Path("."),
) -> None:
    """Remove a thread's worktrees. Branches are kept unless --delete-branches."""

    async def go(b: Bus) -> list[str]:
        if await b.db.get_lease(thread_id):
            raise BusError(f"{thread_id} is running; cancel it first")
        done = []
        for agent in b.worktrees.list_agents(thread_id):
            await b.worktrees.remove(thread_id, agent, force=force)
            if delete_branches:
                await b.worktrees.delete_branch(thread_id, agent)
            done.append(agent)
        return done

    for agent in _run(repo, go):
        console.print(f"removed worktree {thread_id}/{agent}")


def _table(threads: list[Any], leases: dict[str, Any], now: float) -> Table:
    tbl = Table(title="agent-harness threads")
    for col in ("thread", "title", "status", "turn holder", "lease", "hops"):
        tbl.add_column(col)
    for t in threads:
        lease = leases.get(t.id)
        holder = lease.agent_id if lease else "-"
        if lease:
            left = int(lease.expires_at - now)
            state = "awaiting_callback" if lease.mode.value == "async" else "active"
            lease_s = f"{state} ({left}s left)"
        else:
            lease_s = "-"
        tbl.add_row(t.id, t.title[:40], t.status.value, holder, lease_s, f"{t.hop_count}/{t.max_hops}")
    return tbl


@app.command()
def watch(
    interval: float = 1.0,
    once: Annotated[bool, typer.Option("--once")] = False,
    repo: RepoOpt = Path("."),
) -> None:
    """Live view of threads, turn holders and leases."""

    async def go(b: Bus) -> None:
        async def snapshot() -> Table:
            threads = await b.db.list_threads()
            leases = {lease.thread_id: lease for lease in await b.db.list_leases()}
            return _table(threads, leases, time.time())

        if once:
            console.print(await snapshot())
            return
        with Live(await snapshot(), console=console, refresh_per_second=4) as live:
            while True:
                await asyncio.sleep(interval)
                live.update(await snapshot())

    try:
        _run(repo, go)
    except KeyboardInterrupt:
        pass


@app.command()
def mcp(
    agent: Annotated[str, typer.Option("--agent", help="Identity of the agent on this stdio connection.")],
    repo: RepoOpt = Path("."),
) -> None:
    """Serve the bus over stdio for one local agent (used in MCP client configs)."""
    from .mcp_server import build_server

    async def go(b: Bus) -> None:
        if agent not in b.config.agents:
            raise BusError(f"unknown agent {agent!r}")
        await build_server(b, default_agent=agent).run_stdio_async()

    _run(repo, go)


@app.command()
def start(
    port: Annotated[int | None, typer.Option("--port")] = None,
    host: Annotated[str | None, typer.Option("--host")] = None,
    repo: RepoOpt = Path("."),
) -> None:
    """Run the HTTP MCP server and the orchestrator loop."""
    import uvicorn

    from .mcp_server import http_app
    from .orchestrator import Orchestrator

    async def go(b: Bus) -> None:
        h = host or b.config.server.host
        p = port or b.config.server.port
        server = uvicorn.Server(uvicorn.Config(http_app(b, h), host=h, port=p, log_level="warning"))
        from .adapters import build_adapters

        adapters = build_adapters(b.config, b.worktrees.repo, b.worktrees)
        orch = Orchestrator(b, adapters, log=console.print)
        idle = sorted(set(b.config.agents) - set(adapters))
        if idle:
            console.print(
                f"[yellow]no adapter yet for: {', '.join(idle)} (their turns stay pending)[/yellow]"
            )
        console.print(f"MCP endpoint: http://{h}:{p}/mcp  (bearer token required)")
        if b.config.server.public_url:
            console.print(f"public URL for remote agents: {b.config.server.public_url}")
        elif any(a.adapter == "webhook" for a in b.config.agents.values()):
            console.print(
                "[yellow]server.public_url is not set: webhook agents cannot reach the bus[/yellow]"
            )
        async with asyncio.TaskGroup() as tg:
            tg.create_task(server.serve())
            tg.create_task(orch.run())

    try:
        _run(repo, go)
    except KeyboardInterrupt:
        pass


@app.command()
def merge(
    thread_id: str,
    agent: Annotated[str, typer.Option("--agent", help="Agent whose branch to merge.")],
    into: Annotated[
        str | None, typer.Option("--into", help="Target branch (default: the thread's base_ref).")
    ] = None,
    repo: RepoOpt = Path("."),
) -> None:
    """Merge an agent's branch into a local branch after review. Never pushes."""

    async def go(b: Bus) -> str:
        thread = await b.db.get_thread(thread_id)
        if await b.db.get_lease(thread_id):
            raise BusError(f"{thread_id} is running; wait for it or cancel it first")
        target = into or thread.base_ref
        return await b.worktrees.merge(thread_id, agent, target)

    sha = _run(repo, go)
    console.print(f"merged harness/{thread_id}/{agent} → {into or 'base'} at {sha[:10]} (not pushed)")


@token_app.command("create")
def token_create(agent: str, repo: RepoOpt = Path(".")) -> None:
    """Issue a bearer token for a remote agent. Shown once; store it in the agent's connector."""
    from .mcp_server import issue_token

    async def go(b: Bus) -> str:
        if agent not in b.config.agents:
            raise BusError(f"unknown agent {agent!r}")
        return await issue_token(b.db, agent)

    console.print(_run(repo, go), markup=False, highlight=False)


@token_app.command("revoke")
def token_revoke(agent: str, repo: RepoOpt = Path(".")) -> None:
    """Revoke every token of an agent."""
    n = _run(repo, lambda b: b.db.revoke_tokens(agent))
    console.print(f"revoked {n} token(s) for {agent}")
