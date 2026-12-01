"""Issue: arayüz yardımcı fonksiyonları (Node.js ile çalıştırılır; Node yoksa atlanır)."""
import shutil
import subprocess

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js kurulu değil")
def test_arayuz_yardimcilari():
    sonuc = subprocess.run(["node", "tests/arayuz_test.mjs", "static/js/app.js"], capture_output=True, text=True)
    assert sonuc.returncode == 0, sonuc.stdout + sonuc.stderr
