"""Prevent duplicate daily uploads on scheduled or manual retries."""
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

if os.environ.get("AUTO_PUBLISH", "").lower() != "true":
    sys.exit(0)

try:
    c = Credentials(token=None, refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token", client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"])
    c.refresh(Request())
    y = build("youtube", "v3", credentials=c, cache_discovery=False)
    channel = y.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    playlist = channel["contentDetails"]["relatedPlaylists"]["uploads"]
    page = y.playlistItems().list(part="contentDetails", playlistId=playlist, maxResults=50).execute()
    ids = [i["contentDetails"]["videoId"] for i in page.get("items", [])]
    items = y.videos().list(part="snippet,status", id=",".join(ids)).execute().get("items", [])
    tz = ZoneInfo("America/Argentina/Buenos_Aires")
    today = datetime.now(tz).date()
    count = 0
    for item in items:
        stamp = item["status"].get("publishAt") or item["snippet"].get("publishedAt")
        if stamp and datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(tz).date() == today:
            if "Radar GTA" in item["snippet"].get("title", "") or "#Shorts" in item["snippet"].get("description", ""):
                count += 1
    print(f"Shorts detectados para hoy: {count}")
    if count >= 4:
        sys.exit(10)
    if count:
        print("Lote parcial: respaldo bloqueado para evitar duplicados.", file=sys.stderr)
        sys.exit(11)
except Exception as e:
    print(f"No se pudo verificar YouTube: {e}", file=sys.stderr)
    sys.exit(11)
