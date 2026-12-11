"""Comprueba que las dos claves del hackathon funcionan.

Antes de ejecutar, en PowerShell:
    $env:ANTHROPIC_API_KEY = "sk-ant-..."
    $env:HACKATHON_TOKEN   = "hk_..."
Luego:
    python test_setup.py
"""
import os
import sys

import anthropic
import requests

BASE = "https://hackathon-api.bmat.me"
ok = True

# 1) Claude
raw_key = os.environ.get("ANTHROPIC_API_KEY", "")
key = raw_key.strip().strip('"').strip("'")
if not key:
    print("[Claude] Falta ANTHROPIC_API_KEY")
    ok = False
else:
    if key != raw_key:
        print("[Claude] Aviso: la clave tenia espacios/comillas/saltos de linea; los quito.")
    if not key.isascii():
        print("[Claude] Aviso: la clave tiene caracteres raros (no ASCII). Vuelve a copiarla.")
    if os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/") != "https://api.anthropic.com":
        print("[Claude] Aviso: ANTHROPIC_BASE_URL =", os.environ["ANTHROPIC_BASE_URL"])
    try:
        msg = anthropic.Anthropic(api_key=key, max_retries=3).messages.create(
            model="claude-sonnet-5-5",
            max_tokens=50,
            messages=[{"role": "user", "content": "Di 'hola hackathon' y nada mas."}],
        )
        print("[Claude] OK ->", msg.content[0].text)
    except Exception as e:
        print("[Claude] ERROR:", type(e).__name__, e)
        if e.__cause__:
            print("         causa:", repr(e.__cause__))
        ok = False

# 2) BMAT Music API
token = (os.environ.get("HACKATHON_TOKEN") or os.environ.get("BMAT_TOKEN") or "").strip().strip('"').strip("'")
print("[BMAT] /health ->", requests.get(f"{BASE}/health", timeout=30).json())
if not token:
    print("[BMAT] Falta HACKATHON_TOKEN")
    ok = False
else:
    r = requests.get(f"{BASE}/v1/presets",
                     headers={"Authorization": f"Bearer {token}"}, timeout=30)
    if r.ok:
        print("[BMAT] OK ->", r.json())
    else:
        print(f"[BMAT] ERROR {r.status_code}:", r.text[:200])
        ok = False

sys.exit(0 if ok else 1)
