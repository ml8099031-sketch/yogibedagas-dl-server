import html as html_lib
import json
import re

import requests
import yt_dlp
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="yogiBedagas Downloader Server")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Threads hanya memberi data lengkap (og:image + video_versions) ke
# crawler pencari. User-Agent HP biasa dapat halaman tanpa og tag sama
# sekali, makanya versi sebelumnya selalu "tidak ada media".
UA = {"User-Agent": "Googlebot/2.1 (+http://www.google.com/bot.html)"}


@app.get("/")
def root():
    return {
        "status": "ok",
        "service": "yogiBedagas-downloader-server",
        "version": "v3-threads",
    }


def threads_media(url):
    """Ambil video/foto dari postingan Threads publik.

    Video ada di data tertanam halaman sebagai "video_versions", tepat
    sebelum "code" postingan yang diminta. Postingan lain yang ikut
    tampil di halaman yang sama harus diabaikan, jadi pencarian dibatasi
    ke potongan halaman sebelum code postingan ini.
    """
    r = requests.get(url, headers=UA, timeout=20)
    raw = r.text

    thumb = None
    m = re.search(r'property="og:image" content="([^"]+)"', raw)
    if m:
        thumb = html_lib.unescape(m.group(1))

    title = None
    m = re.search(r'property="og:title" content="([^"]+)"', raw)
    if m:
        title = html_lib.unescape(m.group(1))

    links = []
    code = url.rstrip("/").split("/")[-1].split("?")[0]
    # Data tertanam memakai kutip yang di-escape: \"video_versions\":[...]
    text = raw.replace('\\"', '"').replace("\\/", "/")
    m = re.search(r'"code":"' + re.escape(code) + r'"', text)
    if m:
        seg = text[max(0, m.start() - 8000):m.start()]
        found = list(re.finditer(r'"video_versions":(\[.*?\}\]|null)', seg, re.S))
        if found and found[-1].group(1) != "null":
            try:
                versions = json.loads(found[-1].group(1))
            except ValueError:
                versions = []
            seen_heights = set()
            for v in sorted(versions, key=lambda x: -(x.get("height") or 0)):
                height = v.get("height")
                if v.get("url") and height not in seen_heights:
                    seen_heights.add(height)
                    label = f"Download Video {height}p" if height else "Download Video"
                    links.append({"url": v["url"], "label": label})

    if not links:
        for v in re.findall(r'property="og:video(?::url)?" content="([^"]+)"', raw):
            links.append({"url": html_lib.unescape(v), "label": "Download Video"})

    if not links and thumb:
        links.append({"url": thumb, "label": "Download Foto"})

    seen, out = set(), []
    for link in links:
        if link["url"] not in seen:
            seen.add(link["url"])
            out.append(link)
    return {"title": title, "thumbnail": thumb, "links": out}


def ytdlp_media(url):
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "format": "best[ext=mp4]/best",
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    links = []
    if info.get("url"):
        links.append({"url": info["url"], "label": "Download Video"})
    for f in (info.get("formats") or [])[-5:]:
        if f.get("url") and f.get("vcodec") not in (None, "none") and f.get("acodec") not in (None, "none"):
            links.append({"url": f["url"], "label": f"Video {f.get('height') or ''}p".strip()})
    seen, out = set(), []
    for link in links:
        if link["url"] not in seen:
            seen.add(link["url"])
            out.append(link)
    return {"title": info.get("title"), "thumbnail": info.get("thumbnail"), "links": out}


@app.get("/api/download")
def download(url: str = Query(...)):
    try:
        if "threads." in url:
            data = threads_media(url)
        else:
            data = ytdlp_media(url)
        if not data["links"]:
            return {"ok": False, "error": "Tidak ada media ditemukan. Pastikan postingannya publik."}
        return {"ok": True, **data}
    except Exception as e:
        msg = str(e)
        if "Sign in to confirm" in msg or "bot" in msg.lower():
            msg = "YouTube menolak server ini (cek robot). Coba lagi nanti."
        return {"ok": False, "error": msg[:300]}
