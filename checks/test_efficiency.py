"""Isolated regression checks for scheduling, counters, events and sleep."""
import http.client
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
TEMP_ROOT = ROOT / "companion/build/check-temp"
TEMP_ROOT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0,str(ROOT/"companion"))
import collector
import ifentry
import psutil
from companion_core import Runtime
from sampling import Demand, LEASE_SECONDS
from adapter_source import AdapterSource


class DemandTests(unittest.TestCase):
    def test_default_quiet_and_legacy_recovery(self):
        d=Demand()
        self.assertIsNone(d.current(0))
        d.request(0,legacy=True)
        self.assertEqual(d.current(.1),1000)
        d.request(.5,legacy=True)
        self.assertEqual(d.current(.5),500)
        d.request(.75,legacy=True)
        self.assertEqual(d.current(.75),250)
        d.request(2,legacy=True)
        d.request(3,legacy=True)
        d.request(4,legacy=True)
        self.assertEqual(d.current(4.35),1000)
        self.assertIsNone(d.current(8))
        d.request(10,legacy=True)
        self.assertEqual(d.current(10),1000)

    def test_explicit_highest_live_rate_and_timeout(self):
        d=Demand()
        d.request(0,250)
        d.request(1,500)
        d.request(2,1000,detail=True)
        self.assertEqual(d.current(2.5),250)
        self.assertEqual(d.current(3.6),500)
        self.assertEqual(d.current(4.6),1000)
        self.assertIsNone(d.current(5.6))
        self.assertLess(d.detail_until,5.6)
        d.request(6,-10)
        self.assertEqual(d.current(6),1000)
        self.assertEqual(len(d.expiry),3)

    def test_detail_and_local_reads_cannot_slow_wallpaper(self):
        d=Demand()
        for t in range(6):
            d.request(t,500)
            d.request(t+.01,detail=True)
            self.assertEqual(d.current(t+.02),500)
        d.reset()
        self.assertIsNone(d.current(6))
        self.assertEqual(d.detail_until,0)


class Adapters(unittest.TestCase):
    def setUp(self):
        self.engine=collector.Collector('no-file.csv')
        self.addCleanup(self.engine.close)
        self.engine.selected_adapter='Wi-Fi'
        self.engine.manual_adapter=True
        self.provider=Mock()
        self.native=Mock()
        self.engine.adapters=AdapterSource(self.native,self.provider)
        self.publish()
        self.native.resolve.return_value=777
        self.native.counters.return_value=(125,250,True)

    def publish(self,rx=100,tx=200,up=True,absent=False):
        counters={'Ethernet':Obj(bytes_recv=0,bytes_sent=0)}
        stats={'Ethernet':Obj(isup=True)}
        if not absent:
            counters['Wi-Fi']=Obj(bytes_recv=rx,bytes_sent=tx)
            stats['Wi-Fi']=Obj(isup=up)
        self.provider.net_io_counters.return_value=counters
        self.provider.net_if_stats.return_value=stats
        self.provider.net_if_addrs.return_value={k:[Obj(address='192.0.2.2',family=2)] for k in counters}

    def test_fast_path_then_periodic_rediscovery(self):
        s=self.engine.network(0)
        self.assertEqual(s['status'],'warming')
        for i in range(1,40):
            self.native.counters.return_value=(100+25*i,200+50*i,True)
            s=self.engine.network(i/4)
            self.assertEqual(s['downloadBytesPerSecond'],100)
            self.assertEqual(s['uploadBytesPerSecond'],200)
        self.assertEqual(s['sessionReceivedBytes'],975)
        self.assertEqual(self.provider.net_io_counters.call_count,1)
        self.assertEqual(self.provider.net_if_stats.call_count,1)
        self.assertEqual(self.provider.net_if_addrs.call_count,1)
        self.assertEqual(self.native.counters.call_count,39)
        self.publish(1100,2200)
        self.assertEqual(self.engine.network(10)['downloadBytesPerSecond'],100)
        self.assertEqual(self.provider.net_if_addrs.call_count,2)

    def test_missing_manual_adapter_does_not_auto_switch(self):
        self.engine.network(1)
        self.native.counters.side_effect=OSError("renamed")
        self.publish(absent=True)
        offline=self.engine.network(2)
        self.assertEqual(offline['status'],'offline')
        self.assertIsNone(offline["downloadBytesPerSecond"])
        self.assertEqual(offline['adapter'],'Wi-Fi')
        self.assertEqual(self.engine.network(2.5)['status'],'offline')
        self.assertEqual(self.provider.net_if_stats.call_count,2)
        self.publish()
        self.native.counters.side_effect=None
        self.assertEqual(self.engine.network(4)['status'],'warming')
        self.assertEqual(self.engine.network(5)['status'],'online')

    def test_disconnect_reconnect_keeps_no_old_rate(self):
        self.engine.network(1)
        self.engine.network(2)
        self.publish(up=False)
        self.native.counters.return_value=(125,250,False)
        self.assertEqual(self.engine.network(2.25)['status'],'offline')
        self.publish(2000,3000)
        self.native.counters.return_value=(2200,3200,True)
        restored=self.engine.network(2.5)
        self.assertEqual(restored['status'],'warming')
        self.assertIsNone(restored['uploadBytesPerSecond'])
        self.assertEqual(self.engine.network(3.5)['downloadBytesPerSecond'],200)

    def test_same_name_replacement_and_counter_rollover(self):
        orig=self.engine.network(1)
        self.native.resolve.return_value=999
        self.publish(600,1000)
        after=self.engine.network(11)
        self.assertNotEqual(orig['sessionId'],after['sessionId'])
        self.assertIsNone(after['downloadBytesPerSecond'])
        self.native.counters.return_value=(1,2,True)
        rolled=self.engine.network(12)
        self.assertEqual(rolled['sessionReceivedBytes'],0)
        self.assertEqual(rolled['status'],'warming')
        self.assertNotEqual(after['sessionId'],rolled['sessionId'])

    def test_missing_native_api_and_timeout_do_not_freeze_rates(self):
        self.engine.adapters=AdapterSource(None,self.provider)
        self.engine.network(1)
        self.publish(180,260)
        self.assertEqual(self.engine.network(2)['uploadBytesPerSecond'],60)
        self.publish(280,460)
        self.assertEqual(self.engine.network(8)['status'],'warming')
        self.assertEqual(self.provider.net_if_stats.call_count,1)

    def test_transient_native_failure_uses_fresh_fallback(self):
        self.engine.network(1)
        self.native.counters.side_effect=OSError
        self.publish(199,208)
        self.assertEqual(self.engine.network(2)['status'],'warming')
        self.publish(205,210)
        self.assertEqual(self.engine.network(3)['downloadBytesPerSecond'],6)
        self.assertEqual(self.native.counters.call_count,1)

    def test_automatic_adapter_switch_resets_totals(self):
        self.engine.manual_adapter=False
        self.engine.network(1)
        self.publish(up=False)
        self.native.counters.return_value=(125,250,False)
        state=self.engine.network(1.25)
        self.assertEqual(state['adapter'],'Ethernet')
        self.assertEqual(state['status'],'warming')
        self.assertEqual(state['sessionReceivedBytes'],0)


class CacheTests(unittest.TestCase):
    def test_temperature_no_replay_or_repeated_open(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as name:
            path=Path(name)/'temp.json'
            payload=dict(schemaVersion=1,status='online',timestampMs=100000,sensors=[{'key':'0x01','valueC':70}])
            path.write_text(json.dumps(payload))
            source=collector.AlienwareExport(path)
            with patch.object(collector.time,'time',return_value=101):
                self.assertEqual(source.read()['sensors'][0]['valueC'],70)
            with patch.object(collector.time,'time',return_value=107),patch.object(Path,'read_text',side_effect=AssertionError):
                state=source.read()
                self.assertEqual(state['status'],'stale')
                self.assertEqual(state['sensors'],[])
            path.write_text('not json')
            self.assertEqual(source.read()['sensors'],[])
            payload.update(status="offline",timestampMs=round(time.time()*1000))
            path.write_text(json.dumps(payload))
            self.assertEqual(source.read()['sensors'],[])

    def test_temporary_and_persistent_open_conflicts(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as name:
            path=Path(name)/'temp.json'
            payload=dict(schemaVersion=1,status='online',timestampMs=round(time.time()*1000),
                         sensors=[{'key':'0x01','valueC':70}])
            path.write_text(json.dumps(payload))
            source=collector.AlienwareExport(path)
            with patch.object(Path,'read_text',side_effect=[PermissionError(),PermissionError(),json.dumps(payload)]) as read:
                self.assertEqual(source.read()['sensors'][0]['valueC'],70)
                self.assertEqual(read.call_count,3)
            path.write_text(json.dumps(payload)+'  ')
            with patch.object(Path,'read_text',side_effect=PermissionError) as read:
                self.assertEqual(source.read()['sensors'],[])
                self.assertEqual(read.call_count,4)

    def test_preview_only_starts_on_audio_request_and_releases(self):
        s=importlib.util.spec_from_file_location("test_preview",ROOT/"telemetry/audio-loopback.py")
        audio=importlib.util.module_from_spec(s)
        s.loader.exec_module(audio)
        a=audio.AudioProvider()
        self.addCleanup(a.close)
        active=threading.Event()
        released=threading.Event()
        # No device, audio stream, frame injection, or real sound library is used.
        def fake_run():
            while a.wait_for_client():
                released.clear()
                active.set()
                while a.wanted(): a.stop.wait(.01)
                active.clear()
                released.set()
        a.run=fake_run
        a.start()
        self.assertEqual(a.read()['status'],'offline')
        self.assertIsNone(a.thread)
        audio.STALE_SECONDS=.13
        a.request()
        self.assertTrue(active.wait(1))
        thread=a.thread
        self.assertTrue(released.wait(1))
        self.assertEqual(a.read()['status'],'offline')
        a.request()
        self.assertTrue(active.wait(1))
        self.assertIs(a.thread,thread)
        a.close()
        self.assertFalse(thread.is_alive())


class ServerTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir=TEMP_ROOT)
        self.addCleanup(temp.cleanup)
        self.app=Runtime(temp.name,ROOT/'companion/configure.html',0)
        self.addCleanup(self.app.close)
        self.app.start()

    def fetch(self,target='info',key=None,status=200,method="GET",extra=None):
        headers={} if key is None else {'Origin':'null','X-Wallpaper-Read-Key':key}
        headers.update(extra or {})
        c=http.client.HTTPConnection('127.0.0.1',self.app.port,timeout=4)
        try:
            c.request(method,'/api/v1/'+target,headers=headers)
            response=c.getresponse()
            self.assertEqual(response.status,status)
            data=response.read()
            return json.loads(data) if data else None
        finally: c.close()

    def test_info_unauthorized_audio_and_preflight_do_not_start_sampling(self):
        self.fetch("snapshot?intervalMs=250",key="other",status=403)
        self.fetch("snapshot",extra={'Origin':'https://example.org'},status=403)
        self.fetch("snapshot?intervalMs=250",method='OPTIONS',status=204,extra={
            'Origin':'null','Access-Control-Request-Method':'GET',
            'Access-Control-Request-Headers':'X-Wallpaper-Read-Key'})
        self.assertEqual(self.fetch("audio",self.app.key)['status'],'disabled')
        time.sleep(.45)
        state=self.fetch()['sampling']
        self.assertEqual(state["state"],"idle")
        self.assertEqual([state[k] for k in ('sequence','gpuReads','discoveries','requests')],[0]*4)

    def test_actual_sleep_wake_rate_settings_and_closed_threads(self):
        engine=self.app.collector
        key=self.app.key
        start=self.fetch("snapshot?intervalMs=250",key)
        self.assertEqual(start["sampleIntervalMs"],250)
        self.assertIsNone(start['network']['uploadBytesPerSecond'])
        time.sleep(1.14)
        next_frame=self.fetch("snapshot?intervalMs=500",key)
        self.assertGreaterEqual(next_frame["sequence"]-start["sequence"],3)
        self.assertEqual(self.fetch()["sampling"]["targetMs"],250)
        self.fetch("snapshot?view=settings",key)
        self.assertFalse(self.fetch()['sampling']['detail'])
        self.fetch("snapshot?view=settings")
        self.assertTrue(self.fetch()['sampling']['detail'])
        # Keep only the slowest consumer alive after both faster leases expire.
        for _ in range(4):
            time.sleep(1)
            self.fetch('snapshot?intervalMs=1000',key)
        self.assertEqual(self.fetch()['sampling']['targetMs'],1000)
        time.sleep(LEASE_SECONDS+.35)
        idle=self.fetch()['sampling']
        self.assertEqual(idle['state'],'idle')
        for _ in range(20):
            if engine.gpu.lib is None: break
            time.sleep(.05)
        self.assertIsNone(engine.gpu.lib)
        time.sleep(.6)
        self.assertEqual(idle,self.fetch()['sampling'])
        resumed=self.fetch('snapshot?intervalMs=500',key)
        self.assertEqual(resumed['sampleIntervalMs'],500)
        self.assertEqual(len(resumed['history']),1)
        self.assertIsNone(resumed['network']['downloadBytesPerSecond'])
        self.assertGreater(resumed['timestampMs'],next_frame['timestampMs'])
        time.sleep(.85)
        self.assertEqual(self.fetch()['sampling']['targetMs'],500)
        self.app.stop()
        self.assertFalse(any(t.is_alive() for t in engine.threads))

    def test_copy_and_cached_wire_response(self):
        c=self.app.collector
        a=c.read()
        a["cpu"]["status"]="not-owned"
        self.assertNotEqual(c.read()["cpu"]["status"],"not-owned")
        with c.lock:
            self.assertIs(c.read(encoded=True),c.read(encoded=True))
            c.configure({'temperatureSource':'alienware_wmi'})
            self.assertEqual(c.read()['cpu']['temperatureSource'],'alienware_wmi')
            self.assertIsNone(c.read()['cpu']['temperatureC'])

    def test_plain_wallpaper_and_invalid_hint(self):
        key=self.app.key
        self.fetch('snapshot',key)
        self.assertEqual(self.fetch()['sampling']['targetMs'],1000)
        time.sleep(.1)
        self.fetch('snapshot',key)
        self.assertEqual(self.fetch()['sampling']['targetMs'],250)
        self.fetch('snapshot?intervalMs=1')
        self.assertNotEqual(self.fetch()['sampling']['targetMs'],1)


class RealNic(unittest.TestCase):
    def test_alias_counter_consistency(self):
        candidates = psutil.net_if_stats()
        alias = next((nic for nic, info in candidates.items() if info.isup
                      and 'loopback' not in nic.lower()), None)
        if alias is None:
            self.skipTest('No live interface for counter checks')
        luid=ifentry.resolve(alias)
        for _ in range(5):
            a=psutil.net_io_counters(pernic=True,nowrap=False)[alias]
            rx,tx,up=ifentry.counters(alias,luid)
            b=psutil.net_io_counters(pernic=True,nowrap=False)[alias]
            self.assertTrue(a.bytes_recv<=rx<=b.bytes_recv and a.bytes_sent<=tx<=b.bytes_sent)
            self.assertEqual(up,psutil.net_if_stats()[alias].isup)
        with self.assertRaises(OSError):
            ifentry.resolve("missing-Mornye-test-adapter")

if __name__=='__main__':
    unittest.main(verbosity=2)
