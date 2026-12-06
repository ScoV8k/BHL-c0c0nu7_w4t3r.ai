"""CLI: python -m agent [--channel dispatcher|volunteer] [--yes] "event text"   |   python -m agent --acp

Prints the result as JSON on stdout. Logs and the approval prompt go to stderr, so stdout
stays clean (the ACP wrapper will need that).
"""
import argparse
import json
import sys
import time

from .agent import Agent, deny_all
from .llm import OllamaChat


def ask_operator(name: str, args: dict) -> bool:
    print(f"\n[zgoda] Agent chce wykonać {name}({json.dumps(args, ensure_ascii=False)}). Zatwierdzić? [t/N] ",
          end="", file=sys.stderr, flush=True)
    try:
        return input().strip().lower() in ("t", "tak", "y", "yes")
    except EOFError:
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description="Run the dispatcher agent on one event.")
    ap.add_argument("event", nargs="?", help="event text (default: read stdin)")
    ap.add_argument("--channel", default="dispatcher", choices=["dispatcher", "volunteer"])
    ap.add_argument("--yes", action="store_true", help="approve every dangerous action (tests/demo only)")
    ap.add_argument("--deny", action="store_true", help="deny every dangerous action without asking")
    ap.add_argument("--max-steps", type=int, default=6)
    ap.add_argument("--acp", action="store_true", help="run as an ACP server over stdio (JetBrains Air)")
    a = ap.parse_args()
    if a.acp:
        from .acp_server import serve
        serve(max_steps=a.max_steps)
        return
    event = a.event or sys.stdin.read()
    approve = (lambda n, x: True) if a.yes else deny_all if a.deny else ask_operator
    audit = lambda rec: print(f"[audit] {rec.name} {rec.status}", file=sys.stderr)  # noqa: E731

    t0 = time.time()
    res = Agent(OllamaChat(), channel=a.channel, approve=approve, audit=audit, max_steps=a.max_steps).run(event)
    out = res.to_dict() | {"seconds": round(time.time() - t0, 1)}
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
