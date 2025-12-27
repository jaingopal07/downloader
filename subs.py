import requests
import zipfile
import io
import time
from bs4 import BeautifulSoup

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

# ---------- YOUR FUNCTIONS (UNCHANGED LOGIC) ----------

def convert_to_searchable(s):
    return s.strip().replace(" ", "%20")


def search_movie(movie_name):
    movie_name = convert_to_searchable(movie_name)
    url = f"https://345movie.net/search?q={movie_name}"

    webpage = session.get(url, timeout=15).text
    soup = BeautifulSoup(webpage, "lxml")

    scripts = soup.find_all("script")
    scripts_temp = []

    for script in scripts:
        if '\\"media_type\\":\\"movie\\"' in script.text:
            for part in script.text.split("{"):
                if "\\\"media_type\\\":\\\"movie\\\"" in part:
                    scripts_temp.append(part)

    ids, names = [], []
    for script in scripts_temp:
        for val in script.split(","):
            if val.startswith('\\"id\\":'):
                ids.append(int(val[7:]))
            elif val.startswith('\\"title\\":\\"'):
                names.append(val[12:-2])

    return [{"name": names[i], "id": ids[i]} for i in range(len(ids))]


def printf(type_, lst):
    print(f"\nFound {len(lst)} {type_}:\n")
    for i, val in enumerate(lst, 1):
        print(f"{i}.) {val['name']}")


def input_index(type_, lst):
    idx = int(input(f"\nEnter {type_} index: "))
    if idx <= 0 or idx > len(lst):
        print("❌ Invalid index")
        return input_index(type_, lst)
    return lst[idx - 1]

# ------------------------------------------------------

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


# ------------------------------------------------


def main():
    name = input("Enter movie name: ").strip()
    movies = search_movie(name)

    if not movies:
        print("❌ No movies found")
        return

    printf("movies", movies)
    movie = input_index("movie", movies)

    token = login()
    print("\n🔐 Logged in to OpenSubtitles")

    file_id = search_subtitle(token, movie["name"])
    print("🔎 Subtitle found")

    out_name = movie["name"].replace(" ", ".") + ".srt"
    download_subtitle(token, file_id, out_name)


if __name__ == "__main__":
    main()
