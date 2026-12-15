"""휴대폰 업로드 주소 고르기 (12/15: 도커 주소 172.x가 QR에 들어가던 것)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
P = pytest.importorskip('portrait_api')


def test_prefers_wifi_and_skips_docker():
    addrs = [('lo', '127.0.0.1'), ('docker0', '172.17.0.1'), ('br-1a2b', '172.24.0.1'),
             ('enp3s0', '10.0.0.5'), ('wlp2s0', '192.168.0.23')]
    assert P.pick_lan(addrs) == '192.168.0.23'


def test_wired_when_no_wifi_and_none_when_only_virtual():
    assert P.pick_lan([('docker0', '172.17.0.1'), ('eth0', '172.30.1.9')]) == '172.30.1.9'
    assert P.pick_lan([('docker0', '172.17.0.1'), ('lo', '127.0.0.1')]) is None


def test_env_wins(monkeypatch):
    monkeypatch.setenv('HANSEOKBOT_LAN_HOST', '192.168.1.50')
    assert P.lan_host() == '192.168.1.50'
