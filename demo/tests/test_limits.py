from demo.core import JOB_TIMEOUT_SECONDS, LIVE_PER_DAY_TOTAL, LIVE_PER_IP_PER_HOUR, Config, LiveLimiter


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def test_the_numbers_in_the_brief_are_the_defaults():
    assert (LIVE_PER_IP_PER_HOUR, LIVE_PER_DAY_TOTAL, JOB_TIMEOUT_SECONDS) == (3, 60, 300)
    cfg = Config.from_env()
    assert (cfg.per_ip_per_hour, cfg.per_day_total, cfg.job_timeout) == (3, 60, 300)


def test_three_per_ip_per_hour_then_the_window_slides():
    clock = Clock()
    lim = LiveLimiter(3, 60, clock)
    for i in range(3):
        assert lim.try_reserve("1.1.1.1", f"j{i}") is None
        lim.release(f"j{i}")
    assert "this hour" in lim.try_reserve("1.1.1.1", "j3")
    assert lim.try_reserve("2.2.2.2", "other") is None          # another address is unaffected
    lim.release("other")
    clock.t += 3601
    assert lim.try_reserve("1.1.1.1", "j4") is None             # an hour later it is allowed again


def test_daily_total_is_shared_across_addresses():
    clock = Clock()
    lim = LiveLimiter(3, 5, clock)
    for i in range(5):
        assert lim.try_reserve(f"10.0.0.{i}", f"j{i}") is None
        lim.release(f"j{i}")
    assert "daily budget" in lim.try_reserve("10.0.1.1", "j9")
    clock.t += 86401
    assert lim.try_reserve("10.0.1.1", "j10") is None


def test_one_live_job_at_a_time_and_release_frees_the_slot():
    lim = LiveLimiter(3, 60, Clock())
    assert lim.try_reserve("1.1.1.1", "a") is None
    assert "in progress" in lim.try_reserve("2.2.2.2", "b")
    assert lim.busy
    lim.release("b")                       # releasing a job that does not hold the slot changes nothing
    assert lim.busy
    lim.release("a")
    assert not lim.busy
    assert lim.try_reserve("2.2.2.2", "c") is None


def test_a_refused_request_does_not_use_up_quota():
    lim = LiveLimiter(1, 60, Clock())
    assert lim.try_reserve("1.1.1.1", "a") is None
    for _ in range(5):
        assert lim.try_reserve("2.2.2.2", "b") is not None     # refused while busy
    lim.release("a")
    assert lim.try_reserve("2.2.2.2", "c") is None             # still has its full allowance
