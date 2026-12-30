import threading
import time


class AppCache:
    """Thread-safe in-memory TTL cache."""

    def __init__(self):
        self._data = {}
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            val, expires = entry
            if time.time() < expires:
                return val
            del self._data[key]
            return None

    def set(self, key, val, ttl=300):
        with self._lock:
            self._data[key] = (val, time.time() + ttl)


cache = AppCache()
