"""Check GitHub's daily upload ledger without YouTube read scopes."""
import os
import sys
from .daily_ledger import DailyLedger, day_key

if os.environ.get("AUTO_PUBLISH", "").lower() != "true":
    sys.exit(0)

try:
    ledger = DailyLedger(day_key())
    count = ledger.count()
    print(f"Shorts confirmados en GitHub para {ledger.date}: {count}")
    if count == 4:
        sys.exit(10)
    if any(slot.get("status") != "uploaded" or not slot.get("video_id") for slot in ledger.data["slots"].values()):
        print("Lote parcial o subida incierta: se detiene para evitar duplicados.", file=sys.stderr)
        sys.exit(11)
except Exception as exc:
    print(f"No se pudo verificar el historial de GitHub: {exc}", file=sys.stderr)
    sys.exit(11)
