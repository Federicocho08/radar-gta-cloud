"""Weekly original GTA VI analysis; never assembles Shorts."""
import argparse
import json
import os
import re
import subprocess
import sys
import wave
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageDraw, ImageFont
from radar_gta import producer as p

OUT = p.ROOT / "output" / "weekly"

def words(s):
    return re.findall(r"\b[\wÁÉÍÓÚÜÑáéíóúüñ]+\b", s)

def make_script():
    cfg = p.load_config()
    cfg["production"]["max_source_age_days"] = 45
    sources = p.fetch_candidates(cfg, set())
    if not sources:
        raise RuntimeError("No hay fuentes recientes verificables para el análisis semanal.")
    prompt = """Escribí UN análisis original en español rioplatense para Radar GTA sobre un único tema interesante de GTA VI, de 3 a 4 minutos (ideal 3:30). NO juntes noticias ni reutilices guiones de Shorts. Elegí una pregunta concreta y desarrollala en 6 a 10 secciones narrativas: gancho, contexto, evidencia, implicaciones, incertidumbre y conclusión. Usá solo los títulos y resúmenes suministrados; no inventes detalles ni describas filtraciones. Distinguí hechos, rumores y opinión. No rellenes con repeticiones. 390 a 480 palabras totales. Cada sección 40 a 90 palabras. Devolvé JSON con title, description, tags, sections (heading, narration) y source_ids. El título máximo 70 caracteres. Solo citá IDs realmente utilizados.
FUENTES: """ + json.dumps(sources, ensure_ascii=False)
    response = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{p.GEMINI_MODEL}:generateContent",
        params={"key": os.environ["GEMINI_API_KEY"]},
        json={"contents":[{"role":"user","parts":[{"text":prompt}]}],
              "generationConfig":{"responseMimeType":"application/json","temperature":0.65,"maxOutputTokens":6000}},
        timeout=(20,180))
    response.raise_for_status()
    result = json.loads(response.json()["candidates"][0]["content"]["parts"][0]["text"])
    sections = result["sections"]
    total = sum(len(words(s["narration"])) for s in sections)
    if not 6 <= len(sections) <= 10 or not 390 <= total <= 480:
        raise ValueError(f"Guion fuera de rango: {len(sections)} secciones, {total} palabras")
    if any(not 40 <= len(words(s["narration"])) <= 90 for s in sections):
        raise ValueError("Sección fuera de rango de palabras")
    ids = set(result["source_ids"])
    selected = [s for s in sources if s["story_id"] in ids]
    if not selected or ids != {s["story_id"] for s in selected}:
        raise ValueError("Fuentes inválidas")
    result["sources"] = selected
    return result

def slide(title, subtitle, path):
    im = Image.new("RGB",(1920,1080),(12,23,43))
    d = ImageDraw.Draw(im)
    d.rectangle((0,0,1920,18),fill=(52,211,190))
    d.rectangle((100,100,1820,980),outline=(52,211,190),width=4)
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    def fit(text, size, width):
        f=ImageFont.truetype(font,size)
        lines=[]
        for word in text.split():
            if lines and d.textlength(lines[-1]+" "+word,font=f)<=width:
                lines[-1]+=" "+word
            else:
                lines.append(word)
        return f,"\n".join(lines)
    f,t=fit(title.upper(),82,1500)
    d.multiline_text((190,350),t,font=f,fill="white",spacing=20)
    f,t=fit(subtitle,34,1450)
    d.multiline_text((190,750),t,font=f,fill=(52,211,190),spacing=12)
    d.text((190,180),"RADAR GTA  /  GTA VI",font=ImageFont.truetype(font,38),fill=(52,211,190))
    im.save(path)

def run(publish=False, test=False):
    OUT.mkdir(parents=True,exist_ok=True)
    model=p.require_voice_files()
    if test:
        script={"title":"Prueba de Radar GTA","description":"Prueba técnica","tags":["GTA VI"],
                "sources":[{"source":"Prueba","url":"https://example.com"}],
                "sections":[{"heading":f"Sección {i+1}","narration":"Esta es una prueba técnica de la voz argentina de Radar GTA y su nuevo formato horizontal."} for i in range(6)]}
    else:
        script=make_script()
    clips=[]
    durations=[]
    for i,sec in enumerate(script["sections"]):
        stem=OUT/f"{i:02}"
        wav=stem.with_suffix(".wav")
        png=stem.with_suffix(".png")
        mp4=stem.with_suffix(".mp4")
        subprocess.run([sys.executable,"-m","piper","--model",str(model),"--output_file",str(wav)],
                       input=sec["narration"]+"\n",text=True,check=True,timeout=240)
        with wave.open(str(wav)) as w:
            duration=w.getnframes()/w.getframerate()
        durations.append(duration)
        slide(sec["heading"],"Análisis original · Fuentes en la descripción",png)
        subprocess.run(["ffmpeg","-v","error","-y","-loop","1","-framerate","30","-i",str(png),
                        "-i",str(wav),"-t",str(duration),"-vf","scale=2112:1188,zoompan=z='min(zoom+0.00015,1.05)':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=1920x1080:fps=30","-c:v","libx264","-preset","veryfast",
                        "-crf","25","-pix_fmt","yuv420p","-c:a","aac","-b:a","160k",
                        "-ar","48000","-ac","2",str(mp4)],check=True,timeout=300)
        clips.append(mp4)
    duration=sum(durations)
    if not test and not 180<=duration<=240:
        raise RuntimeError(f"Duración real {duration:.1f}s; debe estar entre 180 y 240. No se sube.")
    listing=OUT/"concat.txt"
    listing.write_text("".join("file '"+str(x.resolve())+"'\n" for x in clips))
    final=OUT/"radar_gta_semanal.mp4"
    subprocess.run(["ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",str(listing),
                    "-c","copy","-movflags","+faststart",str(final)],check=True,timeout=120)
    script["duration_seconds"]=duration
    (OUT/"script.json").write_text(json.dumps(script,ensure_ascii=False,indent=2))
    (OUT/"script.txt").write_text(script["title"]+"\n\n"+"\n\n".join(s["heading"]+"\n"+s["narration"] for s in script["sections"]))
    if publish:
        if test:
            raise RuntimeError("La prueba nunca se publica")
        description=script["description"]+"\n\n"+"\n".join(s["source"]+" — "+s["url"] for s in script["sources"])
        video={"title":script["title"],"description":description,"tags":script["tags"],"source":{"source":"Radar GTA","url":script["sources"][0]["url"]},"video_file":str(final)}
        cfg=p.load_config()
        now=datetime.now(ZoneInfo(cfg["timezone"]))
        target=now.replace(hour=20,minute=0,second=0,microsecond=0)
        if target<=now+timedelta(minutes=20):
            target+=timedelta(days=1)
        # Existing uploader adds #Shorts; remove it for horizontal uploads.
        original=p.build_description
        p.build_description=lambda _: description
        try:
            vid=p.upload_to_youtube(video,target,cfg)
        finally:
            p.build_description=original
        print("Programado:",vid,target.isoformat())
    print("Video semanal:",final,"duración:",duration)

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--publish",action="store_true")
    ap.add_argument("--test",action="store_true")
    a=ap.parse_args()
    run(a.publish,a.test)
