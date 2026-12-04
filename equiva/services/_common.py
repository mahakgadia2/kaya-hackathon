"""Helpers shared by every service. A service = one MCP tool = one function returning ToolResponse."""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

from equiva.schemas import ToolResponse, ToolStatus


def stub(tool_name: str, **kw) -> ToolResponse:
    return ToolResponse(tool_name=tool_name, status=ToolStatus.STUB,
                        errors=[f"{tool_name} is not implemented yet"], **kw)


@contextmanager
def timed(resp_holder: dict) -> Iterator[None]:
    """with timed(h): ... ; then h['ms'] holds elapsed milliseconds."""
    t0 = time.perf_counter()
    try:
        yield
    finally:
        resp_holder["ms"] = round((time.perf_counter() - t0) * 1000, 2)
