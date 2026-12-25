"""Fail-closed GitHub ledger for daily Shorts uploads."""
import base64
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo


def day_key(timezone_name="America/Argentina/Buenos_Aires"):
    return datetime.now(ZoneInfo(timezone_name)).date().isoformat()


class DailyLedger:
    def __init__(self, date):
        import requests
        self.requests = requests
        self.date = date
        self.url = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/contents/state/daily/{date}.json"
        self.headers = {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"}
        self.sha = None
        self.data = {"date": date, "slots": {}}
        self.load()

    def load(self):
        r = self.requests.get(self.url, headers=self.headers, timeout=20)
        if r.status_code == 404:
            return
        r.raise_for_status()
        payload = r.json()
        self.sha = payload["sha"]
        data = json.loads(base64.b64decode(payload["content"]))
        if data.get("date") != self.date or not isinstance(data.get("slots"), dict):
            raise RuntimeError("Historial diario inválido; se detiene para evitar duplicados.")
        self.data = data

    def save(self):
        body = {"message": f"chore: update daily Shorts ledger {self.date}", "content": base64.b64encode((json.dumps(self.data, ensure_ascii=False, indent=2)+"\n").encode()).decode(), "branch": "main"}
        if self.sha:
            body["sha"] = self.sha
        r = self.requests.put(self.url, headers=self.headers, json=body, timeout=20)
        r.raise_for_status()
        self.sha = r.json()["content"]["sha"]

    def count(self):
        return sum(s.get("status") == "uploaded" and bool(s.get("video_id")) for s in self.data["slots"].values())

    def assert_new_batch(self):
        if self.data["slots"]:
            raise RuntimeError(f"El lote {self.date} ya tiene registros ({self.count()} confirmados); no se vuelve a subir automáticamente.")

    def claim(self, slot, video):
        key = slot.isoformat()
        if key in self.data["slots"]:
            raise RuntimeError("Horario ya registrado; se evita duplicar.")
        self.data["slots"][key] = {"status": "uploading", "story_id": video["story_id"], "title": video["title"]}
        self.save()
        return key

    def confirm(self, key, video_id):
        self.data["slots"][key].update(status="uploaded", video_id=video_id)
        self.save()
