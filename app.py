
import re
import requests
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
import yt_dlp

app = FastAPI(title="yogiBedagas Downloader Server")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

UA = {"User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"}


@app.get("/")
def root():
    return {"status": "ok", "service": "yogiBedagas-downloader-server"}


def threads_media(url):
    """Ambil video/foto dari postingan Threads publik lewat meta tag halaman."""
    r = requests.get(url, headers=UA, timeout=20)
    html = r.text
    links = []
    for m in re.findall(r'property="og:video(?::url)?" content="([^"]+)"', html):
        links.append({"url": m.replace("&amp;", "&"), "label": "Download Video"})
    for m in re.findall(r'content="([^"]+)" property="og:video(?::url)?"', html):
        links.append({"url": m.replace("&amp;", "&"), "label": "Download Video"})
    for m in re.findall(r'"(?:video_url|url)":"(https:[^"]+?\.mp4[^"]*)"', html):
        u = m.encode().decode("unicode_escape").replace("\\/", "/")
        if u.startswith("http"):
            links.append({"url": u, "label": "Download Video"})
    thumb = None
    m = re.search(r'property="og:image" content="([^"]+)"', html)
    if m:
        thumb = m.group(1).replace("&amp;", "&")
        if not links:
            links.append({"url": thumb, "label": "Download Foto"})
    title = None
    m = re.search(r'property="og:title" content="([^"]+)"', html)
    if m:
        title = m.group(1)
    # buang duplikat
    seen, out = set(), []
    for l in links:
        if l["url"] not in seen:
            seen.add(l["url"])
            out.append(l)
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
    for l in links:
        if l["url"] not in seen:
            seen.add(l["url"])
            out.append(l)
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
