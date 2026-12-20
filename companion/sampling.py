"""Short, bounded demand leases. Only successful snapshot reads drive sampling."""
import hashlib
import mmap
import os
import re
import struct
import time

INTERVALS = (250, 500, 1000)
LEASE_SECONDS = 3.5
FULL = 257


class Demand:
    def __init__(self):
        self.expiry = {ms: 0. for ms in INTERVALS}
        self.detail_until = 0.
        self.legacy_at = None
        self.requests = 0
        self.explicit = 0
        self.inferred = 0

    def request(self, now, interval_ms=None, legacy=False, detail=False):
        if interval_ms in INTERVALS:
            self.explicit += 1
        elif legacy:
            # Already-loaded copies of the wallpaper cannot pass their setting.
            # Infer from successive keyed polls without persisting any identifiers.
            dt = now - self.legacy_at if self.legacy_at is not None else LEASE_SECONDS
            interval_ms = 250 if dt < .385 else 500 if dt < .76 else 1000
            self.legacy_at = now
            self.inferred += 1
        else:
            interval_ms = 1000
        self.requests += 1
        self.expiry[interval_ms] = now + LEASE_SECONDS
        if detail:
            self.detail_until = now + LEASE_SECONDS

    def current(self, now):
        return next((ms for ms in INTERVALS if self.expiry[ms] > now), None)

    def reset(self):
        for interval in self.expiry:
            self.expiry[interval] = 0.
        self.detail_until = 0.
        self.legacy_at = None


def map_name(path, role):
    normal = os.path.normcase(os.path.abspath(path))
    digest = hashlib.sha256(normal.encode('utf8')).hexdigest()[:24]
    return 'Local\\Mornye-AWCC-1-' + digest + '-' + role


class ThermalRequest:
    """A local-session, volatile 8-byte request, with no user data or file writes.
    The worker only accepts a temperature ID it has enumerated, or a full read.
    Expiry covers unclean exit. The preview uses a separate mapping.
    """
    def __init__(self, role='desktop'):
        self.role = role
        self.path = None
        self.mapping = None
        self.error = None
        self.last_mode = 0

    def send(self, path, source, key, detail):
        mode = 0
        if detail:
            mode = FULL
        elif source == 'alienware_wmi':
            mode = int(key, 16)+1 if isinstance(key, str) and re.fullmatch('0x[0-9A-F]{2}', key) else FULL
        if self.path != path:
            self.close()
        try:
            if self.mapping is None:
                if not mode:
                    return
                self.mapping = mmap.mmap(-1, 8, tagname=map_name(path, self.role))
                self.path = path
            if mode or self.last_mode:
                self.mapping[:8] = struct.pack('<q', int(time.time()*1000)*1024 + mode if mode else 0)
            self.last_mode = mode
            self.error = None
        except (OSError, ValueError, OverflowError) as exc:
            self.error = type(exc).__name__
            self.close()

    def close(self):
        if self.mapping is not None:
            try:
                self.mapping[:8] = bytes(8)
            finally:
                self.mapping.close()
        self.mapping = self.path = None
        self.last_mode = 0
