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
if not os.environ.get("ANTHROPIC_API_KEY"):
    print("[Claude] Falta ANTHROPIC_API_KEY")
    ok = False
else:
    try:
        msg = anthropic.Anthropic().messages.create(
            model="claude-sonnet-5-5",
            max_tokens=50,
            messages=[{"role": "user", "content": "Di 'hola hackathon' y nada mas."}],
        )
        print("[Claude] OK ->", msg.content[0].text)
    except Exception as e:
        print("[Claude] ERROR:", e)
        ok = False

# 2) BMAT Music API
token = os.environ.get("HACKATHON_TOKEN") or os.environ.get("BMAT_TOKEN")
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
