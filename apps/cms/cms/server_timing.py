"""Server-Timing header: where a response spent its time on the server.

Shown by the browser's devtools (Network > Timing) and by
`curl -sI URL | grep -i server-timing`, it tells the application's own time
from the network and the platform in front of it (Scaleway, the nginx cache):

    Server-Timing: app;dur=84.2, db;dur=12.5;desc="49 queries"

``app`` is everything from the first middleware to the response, rendering
included; ``db`` is the time spent waiting for the database, a part of ``app``.
Durations only: no query, path or user data goes out.
"""

import time

from django.db import connections


class _QueryTimer:
    def __init__(self):
        self.count = 0
        self.duration = 0.0

    def __call__(self, execute, sql, params, many, context):
        start = time.perf_counter()
        try:
            return execute(sql, params, many, context)
        finally:
            self.duration += time.perf_counter() - start
            self.count += 1


class ServerTimingMiddleware:
    """First in MIDDLEWARE, so that ``app`` covers all the others."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        timer = _QueryTimer()
        start = time.perf_counter()
        wrappers = [connection.execute_wrapper(timer) for connection in connections.all()]
        for wrapper in wrappers:
            wrapper.__enter__()
        try:
            response = self.get_response(request)
        finally:
            for wrapper in reversed(wrappers):
                wrapper.__exit__(None, None, None)
        app = (time.perf_counter() - start) * 1000
        response["Server-Timing"] = (
            f'app;dur={app:.1f}, db;dur={timer.duration * 1000:.1f};desc="{timer.count} queries"'
        )
        return response
