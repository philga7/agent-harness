# Vision

agent-harness lets different AI agents (Claude Code, Grok Build, Grok Bot, and later any OpenAI-compatible
model) work as one team over a shared MCP bus, each in its own git worktree, with the harness enforcing turn
order and stopping runaway loops. Phil's near-term purpose is direct back-and-forth between his Grok Bot side
and his Claude side.

This file is the target. Binding choices live in [DECISIONS.md](DECISIONS.md). Ordering lives in
[ROADMAP.md](ROADMAP.md). How turns move is in [turn-routing.md](turn-routing.md).
