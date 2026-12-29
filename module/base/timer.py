import time as _time
from datetime import datetime, timedelta
from functools import wraps

from alasio.backport.sleep import sleep as _alasio_sleep
from alasio.base.timer import Timer as AlasioTimer


def time():
    """Monotonic high-resolution clock (patched automatically by PatchTime)."""
    return _time.perf_counter()


def sleep(seconds):
    """Precise sleep backed by Alasio (patched automatically by PatchTime)."""
    return _alasio_sleep(seconds)


def timer(function):
    """
    Decorator to time a function, for debug only
    """

    @wraps(function)
    def function_timer(*args, **kwargs):
        start = time()
        result = function(*args, **kwargs)
        cost = time() - start
        print(f'{function.__name__}: {cost:.10f} s')
        return result

    return function_timer


def future_time(string):
    """
    Args:
        string (str): Such as 14:59.

    Returns:
        datetime.datetime: Time with given hour, minute in the future.
    """
    hour, minute = [int(x) for x in string.split(':')]
    future = datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0)
    future = future + timedelta(days=1) if future < datetime.now() else future
    return future


def past_time(string):
    """
    Args:
        string (str): Such as 14:59.

    Returns:
        datetime.datetime: Time with given hour, minute in the past.
    """
    hour, minute = [int(x) for x in string.split(':')]
    past = datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0)
    past = past - timedelta(days=1) if past > datetime.now() else past
    return past


def future_time_range(string):
    """
    Args:
        string (str): Such as 23:30-06:30.

    Returns:
        tuple(datetime.datetime): (time start, time end).
    """
    start, end = [future_time(s) for s in string.split('-')]
    if start > end:
        start = start - timedelta(days=1)
    return start, end


def time_range_active(time_range):
    """
    Args:
        time_range(tuple(datetime.datetime)): (time start, time end).

    Returns:
        bool:
    """
    return time_range[0] < datetime.now() < time_range[1]


class Timer(AlasioTimer):
    def __init__(self, limit, count=0):
        """
        Dual timer for time count and access count.
        Inherits `alasio.base.timer.Timer` and routes clock/sleep through
        module-level `time()`/`sleep()` so both `PatchTime` and legacy
        `patch('module.base.timer.time')` work seamlessly.

        Args:
            limit (int | float): Timer limit
            count (int): Timer access count. Default to 0.
        """
        super().__init__(limit, count=count)

    def start(self):
        """
        Start current timer.
        If timer not started, reached() always return True. So we can have fast first try on:

        interval = Timer(2)
        while 1:
            if interval.reached():
                pass
        """
        if self._start <= 0:
            self._start = time()
            self._access = 0

        return self

    def current_time(self):
        """
        Returns:
            float:
        """
        if self._start > 0:
            diff = time() - self._start
            if diff < 0:
                diff = 0.
            return diff
        else:
            return 0.

    def set(self, current=None, count=None, speed=0.5):
        """
        Set internal state directly

        Args:
            current (int, float):
            count (int):
            speed (int, float):
        """
        if current is not None:
            if count is not None:
                self._start = time() - current
                self._access = count
            else:
                self._start = time() - current
                self._access = int(current / speed)
        elif count is not None:
            self._access = count
        return self

    def pause(self, seconds):
        """Shift start forward by `seconds` to pause elapsed time without resetting."""
        if self._start > 0 and seconds > 0:
            self._start += seconds
        return self

    def reached(self):
        """
        Returns:
            bool:
        """
        # each reached() call is consider as an access
        self._access += 1
        if self._start > 0:
            return self._access > self.count and time() - self._start > self.limit
        else:
            # not started, return True for fast first try
            return True

    def reset(self):
        """
        Reset the timer as if it just started
        """
        self._start = time()
        self._access = 0
        return self

    def wait(self):
        """
        Wait until timer reached.
        """
        if self._start <= 0:
            return self
        diff = self._start + self.limit - time()
        if diff > 0:
            sleep(diff)
        return self

    def show(self):
        from module.logger import logger
        logger.info(str(self))
