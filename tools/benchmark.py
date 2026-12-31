"""Локальные измерения. Telegram заменён тестовой сессией."""

import asyncio
import gc
import tempfile
import time
import tracemalloc
from pathlib import Path
from statistics import median

from sqlalchemy import event

from bot import help_docs
from bot.__main__ import build_dispatcher
from tests.test_buttons import _cb
from tests.test_e2e import ADMIN, GROUP, world


async def run():
    with tempfile.TemporaryDirectory() as folder:
        fixture = world.__wrapped__(Path(folder))
        session, app, feed, message = await anext(fixture)
        sql = []
        engine = app.repo._sm.kw["bind"]
        event.listen(engine.sync_engine, "before_cursor_execute", lambda *args: sql.append(1))
        for name, make in [
            ("message", lambda: message(GROUP, ADMIN, "Добрый день")),
            ("command", lambda: message(GROUP, ADMIN, "/rank")),
            ("start", lambda: message(ADMIN, ADMIN, "/start")),
            ("panel", lambda: _cb(ADMIN, f"pn:{GROUP}")),
            ("help", None),
        ]:
            times = []
            for i in range(31):
                sql.clear()
                session.calls.clear()
                start = time.perf_counter_ns()
                if make:
                    await feed(make())
                else:
                    help_docs.search("как снять мут")
                times.append((time.perf_counter_ns() - start) / 1000)
            print(name, round(median(times[1:])), len(sql), len(session.calls))
        await fixture.aclose()
        gc.collect()
        tracemalloc.start()
        bots = [build_dispatcher(True) for _ in range(3)]
        print(len(bots), "dispatchers KiB", tracemalloc.get_traced_memory()[0] // 1024)


if __name__ == "__main__":
    asyncio.run(run())
