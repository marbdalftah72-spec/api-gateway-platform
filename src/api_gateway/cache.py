# TTL + LRU response cache with statistics.
import threading
import time
from collections import OrderedDict


class ResponseCache:
    def __init__(self, max_entries=512, default_ttl=60.0, clock=None):
        self.max_entries = int(max_entries)
        self.default_ttl = float(default_ttl)
        self.clock = clock or time.time
        self._entries = OrderedDict()   # key -> (expires_at, response)
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def get(self, key):
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self.misses += 1
                return None
            expires_at, response = entry
            if self.clock() > expires_at:
                del self._entries[key]
                self.misses += 1
                return None
            self._entries.move_to_end(key)
            self.hits += 1
            return response.copy()

    def set(self, key, response, ttl=None):
        ttl = self.default_ttl if ttl is None else float(ttl)
        if ttl <= 0 or self.max_entries <= 0:
            return False
        with self._lock:
            self._entries[key] = (self.clock() + ttl, response.copy())
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)
                self.evictions += 1
            return True

    def invalidate(self, key):
        with self._lock:
            return self._entries.pop(key, None) is not None

    def invalidate_prefix(self, prefix):
        with self._lock:
            keys = [k for k in self._entries if k.startswith(prefix)]
            for key in keys:
                del self._entries[key]
            return len(keys)

    def clear(self):
        with self._lock:
            count = len(self._entries)
            self._entries.clear()
            return count

    def stats(self):
        total = self.hits + self.misses
        return {"entries": len(self._entries), "hits": self.hits,
                "misses": self.misses, "evictions": self.evictions,
                "hit_rate": round(self.hits / total, 4) if total else 0.0,
                "max_entries": self.max_entries}

    def __len__(self):
        return len(self._entries)

    def __contains__(self, key):
        return self.get(key) is not None
