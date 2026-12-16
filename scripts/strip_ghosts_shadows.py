#!/usr/bin/env python3
"""Remove the optional 'shadows' service from the vendored GHOSTS compose.

The dustinupdyke/ghosts-shadows:latest image is unavailable on Docker Hub (pull
access denied), which aborts the whole `docker compose pull`. It's the optional
LLM content generator (a 3.4 GB image needing heavy local inference) and nothing
else in the stack depends on it, so drop just that one service. Idempotent and a
no-op if the service is already gone.
"""
import sys


def strip_shadows(text: str) -> str:
    lines = text.split("\n")
    out = []
    i = 0
    n = len(lines)
    while i < n:
        if lines[i] == "  shadows:":
            i += 1
            # consume the block body: blank lines or lines indented deeper than
            # the 2-space service key, up to the next service (or EOF).
            while i < n and (lines[i].strip() == "" or lines[i].startswith("   ")):
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


if __name__ == "__main__":
    path = sys.argv[1]
    with open(path) as fh:
        original = fh.read()
    with open(path, "w") as fh:
        fh.write(strip_shadows(original))
