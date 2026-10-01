class HealthBudgetExpired(TimeoutError):
    """A health phase exhausted its wall-clock budget, including body reads."""


@contextmanager
def hard_health_budget(seconds):
    require(0 < seconds <= 30, 'invalid_health_budget')
    require(signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0), 'existing_alarm_timer')
    previous = signal.getsignal(signal.SIGALRM)

    def expired(signum, frame):
        raise HealthBudgetExpired('health_wall_clock_budget_exhausted')

    signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def ready_health():
    deadline = time.monotonic() + 30
    with hard_health_budget(30):
        while True:
            try:
                return health(deadline=deadline)
            except Exception as exc:
                if isinstance(exc, HealthBudgetExpired):
                    raise
                if isinstance(exc, HTTPError) and 400 <= exc.code < 500:
                    raise  # A denied request is not a startup-readiness retry.
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise
                time.sleep(min(1, remaining))
