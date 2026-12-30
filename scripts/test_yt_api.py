import os
import requests
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("YOUTUBE_API_KEY")

if not API_KEY:
    raise ValueError("ERROR: .env file mein YOUTUBE_API_KEY nahi mili!")

BASE = "https://www.googleapis.com/youtube/v3"

def smoke_test(handle="@YouTubeCreators", creator_id="Creator_TEST", max_videos=5):
    # 1. Channel ka uploads playlist ID nikaalna (1 quota unit)
    r1 = requests.get(
        f"{BASE}/channels",
        params={"part": "contentDetails,statistics", "forHandle": handle, "key": API_KEY},
        timeout=15,
    )
    r1.raise_for_status()
    items = r1.json().get("items", [])
    if not items:
        raise ValueError(f"Channel nahi mila: {handle}")

    uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]

    # 2. Latest 5 video IDs nikaalna (1 quota unit)
    r2 = requests.get(
        f"{BASE}/playlistItems",
        params={"part": "contentDetails", "playlistId": uploads_id, "maxResults": max_videos, "key": API_KEY},
        timeout=15,
    )
    r2.raise_for_status()
    video_ids = [it["contentDetails"]["videoId"] for it in r2.json().get("items", [])]

    # 3. Video metadata + real stats nikaalna (1 quota unit)
    r3 = requests.get(
        f"{BASE}/videos",
        params={"part": "snippet,contentDetails,statistics", "id": ",".join(video_ids), "key": API_KEY},
        timeout=15,
    )
    r3.raise_for_status()

    print(f"SUCCESS: {creator_id} ke {len(video_ids)} real videos pull ho gaye!\n")
    for idx, v in enumerate(r3.json().get("items", []), start=1):
        snip = v["snippet"]
        stats = v.get("statistics", {})
        dur = v["contentDetails"].get("duration", "N/A")
        print(
            f"{idx}. [{creator_id}] Date: {snip['publishedAt'][:10]} | "
            f"Views: {stats.get('viewCount', '0')} | "
            f"Likes: {stats.get('likeCount', '0')} | "
            f"Comments: {stats.get('commentCount', '0')} | "
            f"Dur: {dur} | Title: {snip['title'][:50]}..."
        )

if __name__ == "__main__":
    smoke_test()