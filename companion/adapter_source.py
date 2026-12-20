"""Separate adapter discovery from live counters. Only the selected NIC is polled."""
import re
import psutil

try:
    import ifentry
except (ImportError, OSError, AttributeError):
    ifentry = None

EXCLUDED = re.compile(r'loopback|veth|hyper-v|virtual|vmware|bluetooth|docker|wsl|isatap|teredo', re.I)
DISCOVERY_SECONDS = 10.0
RETRY_SECONDS = 2.0


def first_choice(options, counters):
    names = [o['name'] for o in options if o['suggested']]
    if not names:
        names = [o['name'] for o in options if o['isUp'] and not re.search('loopback', o['name'], re.I)]
    if names:
        return max(names, key=lambda n: counters[n].bytes_recv + counters[n].bytes_sent)


class AdapterSource:
    def __init__(self, native=ifentry, provider=psutil):
        self.native = native
        self.provider = provider
        self.scans = 0
        self.single_reads = 0
        self.invalidate()

    def invalidate(self):
        self.name = self.luid = None
        self.next_scan = 0.0
        self.options = []
        self.up = False
        self.known = False

    def _discover(self, now, requested, manual):
        self.scans += 1
        self.next_scan = now + RETRY_SECONDS
        self.known = self.up = False
        self.name = requested
        self.options = []
        self.luid = None
        counters = self.provider.net_io_counters(pernic=True, nowrap=False)
        stats = self.provider.net_if_stats()
        addresses = self.provider.net_if_addrs()
        for name in counters:
            up = bool(stats.get(name) and stats[name].isup)
            connected = any(a.address and not a.address.startswith(('127.', '169.254.', '::1', 'fe80:'))
                            for a in addresses.get(name, []) if a.family in (2, 23))
            self.options.append({'name': name, 'isUp': up, 'hasAddress': connected,
                                 'suggested': bool(up and connected and not EXCLUDED.search(name))})
        if not manual and not (requested in counters and stats.get(requested) and stats[requested].isup):
            self.name = first_choice(self.options, counters)
        self.known = self.name in counters and self.name in stats
        self.up = self.known and stats[self.name].isup
        if not self.known:
            return None
        self.next_scan = now + (DISCOVERY_SECONDS if self.up else RETRY_SECONDS)
        if self.native:
            try:
                self.luid = self.native.resolve(self.name)
            except (OSError, ValueError):
                self.next_scan = now + RETRY_SECONDS
        item = counters[self.name]
        return (item.bytes_recv, item.bytes_sent) if self.up else None

    def sample(self, now, name, manual):
        if now >= self.next_scan or name != self.name:
            return self._discover(now, name, manual)
        if not self.known:
            return None
        if self.luid is not None:
            try:
                rx, tx, up = self.native.counters(name, self.luid)
                self.single_reads += 1
                if up == self.up:
                    return (rx, tx) if up else None
            except (OSError, ValueError):
                # An invalid LUID, rename or hardware change needs immediate discovery.
                # Do not immediately retry a broken native provider on every sample.
                result = self._discover(now, name, manual)
                self.luid = None
                self.next_scan = now + RETRY_SECONDS
                return result
            return self._discover(now, name, manual)
        # Fallback for an unsupported native API. Do not reuse an old byte count.
        counters = self.provider.net_io_counters(pernic=True, nowrap=False)
        if name not in counters:
            return self._discover(now, name, manual)
        if not self.up:
            return None
        item = counters[name]
        return item.bytes_recv, item.bytes_sent
