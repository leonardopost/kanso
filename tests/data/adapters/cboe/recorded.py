"""The exchange's files in the shape they were measured in, served through no socket.

Each file was read from the public address on 2026-12-28 with no credential;
`fixtures/provenance.json` gives its url, status and what was served. The header, the number
format and the dates of the rows kept are the served file's; every value is invented, because
the source's terms do not allow its data to be distributed. `unknown.xml` is the answer to a
symbol the source has no file for, as served.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kanso.data.adapters.cboe.history import Response

FIXTURES = Path(__file__).parent / "fixtures"

PROVENANCE: dict[str, Any] = json.loads((FIXTURES / "provenance.json").read_text("utf-8"))["files"]

BY_URL: dict[str, str] = {entry["url"]: name for name, entry in PROVENANCE.items()}


@dataclass
class Replay:
    """The answer kept for each request, or a body a test states in its place."""

    stated: Mapping[str, bytes] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)

    def __call__(self, url: str) -> Response:
        self.asked.append(url)
        name = BY_URL[url]
        if name in self.stated:
            return Response(status=200, body=self.stated[name])
        return Response(int(PROVENANCE[name]["status"]), (FIXTURES / name).read_bytes())
