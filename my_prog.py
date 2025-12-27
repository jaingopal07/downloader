import requests
from bs4 import BeautifulSoup
from pathlib import Path
from yt_dlp import YoutubeDL
from playwright.sync_api import sync_playwright
import time
import os 
import threading
import io 
import zipfile


# ================= CONFIG ==================

API_KEY = "ITFN1Tdkj5K7RtsNhCboUMFpOb1pDTtU"
USERNAME = "jaingopal"
PASSWORD = "GjGj@011907"

BASE = "https://api.opensubtitles.com/api/v1"

# ==========================================

# Persistent session (CRITICAL)
session = requests.Session()
session.headers.update({
    "Api-Key": API_KEY,
    "User-Agent": "SubtitleDownloader/1.0",
    "Content-Type": "application/json",
})


# ---------- OPENSUBTITLES API FUNCTIONS ----------

def login():
    r = session.post(
        f"{BASE}/login",
        json={"username": USERNAME, "password": PASSWORD},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()["token"]


def search_subtitle(token, query, lang="en"):
    time.sleep(1.5)  # IMPORTANT (avoid reset)

    r = session.get(
        f"{BASE}/subtitles",
        headers={"Authorization": f"Bearer {token}"},
        params={
            "query": query,
            "languages": lang,
            "order_by": "download_count",
            "order_direction": "desc",
        },
        timeout=10,
    )
    r.raise_for_status()

    data = r.json()["data"]
    if not data:
        raise Exception("No subtitles found")

    return data[0]["attributes"]["files"][0]["file_id"]


def download_subtitle(token, file_id, out_name):
    import gzip
    import requests
    import time

    # polite delay before asking for CDN file
    time.sleep(2.5)

    r = session.post(
        f"{BASE}/download",
        headers={"Authorization": f"Bearer {token}"},
        json={"file_id": file_id},
        timeout=10,
    )
    r.raise_for_status()

    link = r.json()["link"]

    # IMPORTANT: use a FRESH session for CDN
    cdn = requests.Session()
    cdn.headers.update({
        "User-Agent": "Mozilla/5.0",
        "Accept": "*/*",
    })

    try:
        z = cdn.get(link, timeout=30)
        z.raise_for_status()
    except requests.exceptions.ConnectionError:
        # single slow retry
        time.sleep(4)
        z = cdn.get(link, timeout=30)
        z.raise_for_status()

    content = z.content

    # ---- ZIP ----
    if content[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(content)) as zipf:
            for name in zipf.namelist():
                if name.lower().endswith(".srt"):
                    with open(out_name, "wb") as f:
                        f.write(zipf.read(name))
                    print(f"\n✅ Subtitle saved as: {out_name}")
                    return

    # ---- GZIP ----
    if content[:2] == b"\x1f\x8b":
        srt = gzip.decompress(content)
        with open(out_name, "wb") as f:
            f.write(srt)
        print(f"\n✅ Subtitle saved as: {out_name}")
        return

    # ---- PLAIN SRT ----
    if b"-->" in content[:2000]:
        with open(out_name, "wb") as f:
            f.write(content)
        print(f"\n✅ Subtitle saved as: {out_name}")
        return

    raise Exception("Subtitle download blocked or expired")


# ------------------ helpers ------------------

def sizeof_fmt(num):
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if num < 1024:
            return f"{num:.2f} {unit}"
        num /= 1024
    return f"{num:.2f} PB"


def sanitize(name: str) -> str:
    temp_name=""
    str="[\\/:*?\"<>|] "
    for ch in name:
        if ( ch in str ):
            if(len(temp_name) and temp_name[-1]=='.'):
                continue
            else:
                temp_name+='.'
        else:
            temp_name+=ch
    return temp_name



# ------------------ m3u8 finder ------------------

def find_m3u8_movie(url, timeout=30):
    print("\nFetching page for m3u8 URLs...")
    found = []

    with sync_playwright() as p:
        browser = p.firefox.launch(headless=False)
        page = browser.new_page()

        # Listen BEFORE navigation
        page.on(
            "request",
            lambda r: found.append(r.url) if ".m3u8" in r.url else None
        )

        page.goto(url, wait_until="domcontentloaded", timeout=30000)

        # Try to trigger video playback
        try:
            page.click("video", timeout=5000)
        except:
            pass

        start = time.time()

        # WAIT LOOP
        while time.time() - start < timeout:
            if found:
                break
            page.wait_for_timeout(500)

        browser.close()

    if found:
        print("✅ FOUND m3u8:")
        for f in found:
            print(f)
        return found[-1]

    print("❌ No m3u8 stream found")
    return None


def find_m3u8_tv(url, timeout=120):
    print("\n🔍 Opening page and listening for m3u8 URLs...")
    found = []
    user_done = False
    enter_time = None

    # ⌨️ Listen for ENTER in background
    def wait_for_enter():
        nonlocal user_done, enter_time
        input("⌨️ Press ENTER when ready to stop (after selecting episode)\n")
        user_done = True
        enter_time = time.time()
        print("🟡 ENTER pressed — waiting 3 seconds if m3u8 already found...")

    threading.Thread(target=wait_for_enter, daemon=True).start()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()

        # 🎧 Always listen
        def capture_response(resp):
            ct = resp.headers.get("content-type", "")
            if ".m3u8" in resp.url or "application/vnd.apple.mpegurl" in ct:
                if resp.url not in found:
                    print("🎯 FOUND M3U8:", resp.url)
                    found.append(resp.url)

        page.on("response", capture_response)

        page.goto(url, wait_until="domcontentloaded", timeout=30000)

        # Try autoplay once
        try:
            page.click("video", timeout=5000)
        except:
            try:
                page.keyboard.press("Space")
            except:
                pass

        # ⏳ WAIT LOOP
        start = time.time()
        while time.time() - start < timeout:
            # ✅ Break only after ENTER + found + 3 sec grace
            if user_done and found and (time.time() - enter_time) >= 3:
                break

            page.wait_for_timeout(200)

        browser.close()

    if not found:
        print("❌ No m3u8 found")
        return None

    print("\n✅ Final m3u8 URLs:")
    for u in found:
        print(u)

    return found[-1]




# ------------------ quality selector ------------------

def choose_quality(m3u8_url: str) -> tuple[str, dict]:
    with YoutubeDL({"quiet": True}) as ydl:
        info = ydl.extract_info(m3u8_url, download=False)


    duration = info.get("duration", 0)

    print("\nAvailable qualities:\n")
    formats = {}

    for f in info["formats"]:
        if f.get("height") and f.get("tbr"):
            size_bytes = int((f["tbr"] * 1000 * duration) / 8) if duration else None
            size_str = "~" + sizeof_fmt(size_bytes) if size_bytes else "Unknown"

            print(
                f"ID: {f['format_id']:15} | "
                f"{f['height']}p | "
                f"{int(f['tbr'])} kbps | "
                f"Size: {size_str}"
            )

            formats[f["format_id"]] = f
        
        
    if not formats:
        return None

    while(True):
        choice = input("\nEnter format ID to download: ").strip()
        if choice not in formats:
            print("Invalid format ID selected")
            continue
        return choice, info
    

# ------------------ downloader ------------------

def download(m3u8_url: str, format_id: str, title):
    out_dir = Path("downloads")
    out_dir.mkdir(exist_ok=True)

    safe_title = sanitize(title)

    ydl_opts = {
        "format": format_id,
        "outtmpl": str(out_dir / f"{safe_title}.%(ext)s"),
        "merge_output_format": "mp4",
        "concurrent_fragment_downloads": 10,
        "continuedl": True,
        "quiet": False,
    }

    with YoutubeDL(ydl_opts) as ydl:
        ydl.download([m3u8_url])
        

def download_without_format(m3u8_url: str, title):
    out_dir = Path("downloads")
    out_dir.mkdir(exist_ok=True)

    safe_title = sanitize(title)

    ydl_opts = {
        "outtmpl": str(out_dir / f"{safe_title}.%(ext)s"),
        "merge_output_format": "mp4",
        "concurrent_fragment_downloads": 10,
        "continuedl": True,
        "quiet": False,
    }

    with YoutubeDL(ydl_opts) as ydl:
        ydl.download([m3u8_url])


def take_input():
    inp=input("What do you want to search movie/tv (m for movie t for tv and q for quit): ")
    inp=inp.strip()
    if(inp=='q'):
        exit(1)
    if(inp=="m"):
        movie_name=input("Enter the name of the movie that you want to download: ")
        return ['movie',movie_name]
    elif (inp=="t"):
        tv_name=input("Enter the name of the tv series that you want to download: ")
        return ['tv',tv_name]
    else:
        print("Wrong Input!!")
        return take_input()
        
        
def convert_to_searchable(str):
    ans=""
    str=str.strip()
    for ch in str:
        if(ch==' '):
            ans+="%20"
        else:
            ans+=ch
    return ans

def search_movie(movie_name):
    movie_name=convert_to_searchable(movie_name)
    url = f"https://345movie.net/search?q={movie_name}"
    webpage=requests.get(url).text

    soup=BeautifulSoup(webpage,'lxml')
    scripts=soup.find_all('script')
    scripts_temp=[]
    for script in scripts :
        if('\\"media_type\\":\\"movie\\"' in script.text ):
            script_temp=script.text.split('{')
            for movie_scr in script_temp:
                if("\\\"media_type\\\":\\\"movie\\\"" in movie_scr):
                    scripts_temp.append(movie_scr)
                    
    scripts=scripts_temp
    ids=[]
    names=[]
    for script in scripts:
        script_parsed=script.split(',')
        for script_parsed_vals in script_parsed:
            if(script_parsed_vals[:7]=='\\"id\\":'):
                ids.append(int(script_parsed_vals[7:]))
            elif(script_parsed_vals[:12]=='\\"title\\":\\"'):
                names.append(script_parsed_vals[12:-2])
    
    movies=[]
    for i in range(len(ids)):
        movies.append({'name':names[i],'id':ids[i]})
    return movies
    
    
def printf(type,lst):
    print(f"Here are the {len(lst)} {type} found!")
    i=1
    for val in lst:
        print(f"{i}.) {val['name']}")
        i+=1
    return 

def search_tv(tv_name):
    tv_name=convert_to_searchable(tv_name)
    url = f"https://345movie.net/search?q={tv_name}"
    webpage=requests.get(url).text
    
    soup=BeautifulSoup(webpage,'lxml')
    scripts=soup.find_all('script')
    scripts_temp=[]
    for script in scripts :
        if('\\"media_type\\":\\"tv\\"' in script.text ):
            script_temp=script.text.split('{')
            for tv_scr in script_temp:
                if("\\\"media_type\\\":\\\"tv\\\"" in tv_scr):
                    scripts_temp.append(tv_scr)
                    
    scripts=scripts_temp
    ids=[]
    names=[]
    for script in scripts:
        script_parsed=script.split(',')
        for script_parsed_vals in script_parsed:
            if(script_parsed_vals[:7]=='\\"id\\":'):
                ids.append(int(script_parsed_vals[7:]))
            elif(script_parsed_vals[:11]=='\\"name\\":\\"'):
                names.append(script_parsed_vals[11:-2])
    tvs=[]
    for i in range(len(ids)):
        tvs.append({'name':names[i],'id':ids[i]})
    return tvs
    
def input_index(type,lst):
    inp=int(input(f"Enter which {type} you want to download by the index written in front: "))
    
    if(inp>len(lst) or inp<=0):
        print("Index out of range")
        return input_index(type,lst)
    
    return lst[inp-1]
    

def load_movie(movie):
    m3u8_link=find_m3u8_movie(f'https://456movie.net/movie/watch/{movie['id']}')
    qlt=choose_quality(m3u8_link)
    if(qlt is None):
        download_without_format(m3u8_link,movie['name'])
    else:
        format_id, info = qlt
        download(m3u8_link,format_id,movie['name'])
    return 

def load_tv(tv):
    m3u8_link=find_m3u8_tv(f'https://456movie.net/tv/watch/{tv['id']}')
    qlt=choose_quality(m3u8_link)
    if(qlt is None):
        download_without_format(m3u8_link,tv['name'])
    else:
        format_id, info = qlt
        download(m3u8_link,format_id,tv['name'])
    return 
    

def main():
    inp=take_input()
    
    if(inp[0]=='movie'):
        movies=search_movie(inp[1])
        
        if( not len(movies) ):
            print("No movie by this name")
            exit(0)
            
        printf('movies',movies)
        movie=input_index('movie',movies)
        load_movie(movie)
        print("Your movie is successfully downloaded!")
        os.chdir("downloads") 
        token = login()
        print("\n🔐 Logged in to OpenSubtitles")

        file_id = search_subtitle(token, movie["name"])
        print("🔎 Subtitle found")

        out_name = movie["name"].replace(" ", ".") + ".srt"
        download_subtitle(token, file_id, out_name)
        
        
    else:
        tvs=search_tv(inp[1])
        
        if( not len(tvs) ):
            print("No movie by this name")
            exit(0)

        printf('tvs shows',tvs)
        tv=input_index('tv show',tvs)
        load_tv(tv)
        print("Your show is successfully downloaded")
    
    
if __name__=="__main__":
    main()