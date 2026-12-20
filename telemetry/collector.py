"""Compatibility adapter for the optional Python service in the full source tree."""
from pathlib import Path
import importlib.util
import sys

ROOT = Path(__file__).resolve().parent
# Resolve the sibling collector's imports locally, even when launched from another cwd.
source = ROOT.parent / 'companion'
if not (source / 'collector.py').is_file():
    raise ImportError('Keep the companion/ folder alongside telemetry/ in the full download')
spec = importlib.util.spec_from_file_location('mornye_hardware', source / 'collector.py')
hardware = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(source))
try:
    spec.loader.exec_module(hardware)
finally:
    sys.path.pop(0)

audio_spec = importlib.util.spec_from_file_location('mornye_loopback', ROOT / 'audio-loopback.py')
_audio_module = importlib.util.module_from_spec(audio_spec)
audio_spec.loader.exec_module(_audio_module)

INTERVAL = hardware.INTERVAL
HWiNFOLog = hardware.HWiNFOLog
AlienwareExport = hardware.AlienwareExport
psutil = hardware.psutil


class Collector(hardware.Collector):
    def __init__(self, sensor_log, settings_path=None):
        super().__init__(sensor_log, settings_path)
        self.audio = _audio_module.AudioProvider()
        self.thermal = hardware.ThermalRequest('preview')

    def read_audio(self):
        return self.audio.request()
