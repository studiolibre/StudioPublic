#!/usr/bin/env python3
"""A Ajuda empacotada nos apps (AjudaSaude.json) está em dia com as perguntas frequentes e os assuntos do suporte."""
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
r = subprocess.run([sys.executable, str(RAIZ / "scripts" / "gerar_ajuda_app.py"), "--conferir"], capture_output=True, text=True)
print(r.stdout.strip() or r.stderr.strip())
sys.exit(r.returncode)
