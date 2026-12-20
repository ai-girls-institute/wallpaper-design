"""No administrator privileges or physical sensor calls; the PowerShell loop uses fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
TEMP_ROOT = ROOT / "companion/build/check-temp"
TEMP_ROOT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "companion"))
from sampling import ThermalRequest
from collector import AlienwareExport


class ThermalIntegration(unittest.TestCase):
    def test_cross_process_session_and_expiry(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT,prefix="ps-session-") as name:
            root = Path(name)
            output = root/"alienware-live.json"
            reader = AlienwareExport(output)
            heartbeat = root/"owner.heartbeat"
            stop = root/"stop.signal"
            heartbeat.touch()
            desktop, preview = ThermalRequest(), ThermalRequest("preview")
            child = subprocess.Popen(
                [str(Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"),
                 "-NoProfile","-NonInteractive","-File",str(ROOT/"checks/thermal-fixture.ps1"),
                 "-Root",str(root),"-RunLoop"], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW)
            def wait_for(mode, after=0, refresh=None):
                deadline = time.monotonic()+8
                data={}
                while time.monotonic() < deadline:
                    heartbeat.touch()
                    if refresh: refresh()
                    if output.exists():
                        data=reader._load()
                        if data["mode"]==mode and data["timestampMs"] > after:
                            return data
                    if child.poll() is not None:
                        self.fail("fixture exited: "+child.stdout.read().decode(errors='replace'))
                    time.sleep(.15)
                self.fail(f"Mode {mode} not observed: {data}")
            def selected(): desktop.send(output,'alienware_wmi','0x01',False)
            try:
                idle=wait_for('idle')
                self.assertEqual(idle["readCycles"],0)
                first=wait_for('selected',refresh=selected)
                self.assertIsNone(desktop.error)
                self.assertEqual(first["sensors"][0]["valueC"],63)
                self.assertEqual(first["discoveries"],1)
                second=wait_for('selected',first["timestampMs"],selected)
                self.assertEqual(second['measurements'],1)
                self.assertEqual(second['discoveries'],1)
                def multi():
                    selected()
                    preview.send(output,'alienware_wmi','0x06',True)
                full=wait_for('all',refresh=multi)
                self.assertEqual(full['measurements'],6)
                self.assertEqual(full['discoveries'],1)
                self.assertEqual(full["sensors"][1]["valueC"],45)
                preview.close()
                single=wait_for('selected',full["timestampMs"],selected)
                self.assertIsNone(single["sensors"][1]["valueC"])
                # Keep the map open but do not renew. An abandoned client should expire.
                idle=wait_for('idle',single["timestampMs"])
                self.assertEqual(idle["measurements"],0)
                self.assertEqual(AlienwareExport(output).read()["status"],'warming')
                time.sleep(1.1)
                self.assertEqual(json.loads(output.read_text(encoding="utf8"))["timestampMs"],idle["timestampMs"])
                again=wait_for('selected',refresh=selected)
                self.assertEqual(again["discoveries"],2)
                self.assertEqual(again["sensors"][0]["valueC"],63)
                print(json.dumps({k:{"cycles":v["readCycles"],"discoveries":v["discoveries"],"mode":v["mode"]}
                      for k,v in dict(first=first,second=second,full=full,single=single,idle=idle,resume=again).items()}))
            finally:
                desktop.close()
                preview.close()
                stop.touch()
                lines=child.communicate(timeout=15)[0].decode(errors='replace')
                if lines: print(lines.strip())
                self.assertEqual(child.returncode,0)


if __name__=='__main__':
    unittest.main(verbosity=2)
