from app.rate_limit import SlidingWindowRateLimiter


def test_rate_limiter_enforces_limit_and_resets_after_window():
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)

    ok1, wait1 = limiter.allow("ip-1", now=100.0)
    ok2, wait2 = limiter.allow("ip-1", now=110.0)
    ok3, wait3 = limiter.allow("ip-1", now=120.0)

    assert ok1 is True and wait1 == 0
    assert ok2 is True and wait2 == 0
    assert ok3 is False and wait3 >= 40

    # Different client is unaffected
    other_ok, _ = limiter.allow("ip-2", now=120.0)
    assert other_ok is True

    # After 60s window expires for first request, client is allowed again
    ok4, wait4 = limiter.allow("ip-1", now=161.0)
    assert ok4 is True and wait4 == 0
