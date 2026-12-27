import os
import json
import zipfile
import requests
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

# ১. সর্বশেষ তৈরি হওয়া পেন্ডিং ভিডিও GitHub Artifact থেকে ডাউনলোড
headers = {
    "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
    "Accept": "application/vnd.github+json",
}
repo = os.environ["GITHUB_REPOSITORY"]
r = requests.get(f"https://api.github.com/repos/{repo}/actions/artifacts?name=pending-video", headers=headers)
r.raise_for_status()

artifacts = [a for a in r.json().get("artifacts", []) if not a.get("expired")]
if not artifacts:
    raise RuntimeError("কোনো পেন্ডিং ভিডিও পাওয়া যায়নি! আগে ভিডিও তৈরি করুন।")

artifacts.sort(key=lambda x: x["created_at"], reverse=True)
dl = requests.get(artifacts[0]["archive_download_url"], headers=headers)
dl.raise_for_status()

with open("artifact.zip", "wb") as f:
    f.write(dl.content)

with zipfile.ZipFile("artifact.zip", "r") as z:
    z.extractall(".")

with open("pending_meta.json", "r", encoding="utf-8") as f:
    meta = json.load(f)

# ২. YouTube ভিডিওটি Unlisted থেকে Public করা
creds = Credentials(
    token=None,
    refresh_token=os.environ["YT_REFRESH_TOKEN"],
    token_uri="https://oauth2.googleapis.com/token",
    client_id=os.environ["YT_CLIENT_ID"],
    client_secret=os.environ["YT_CLIENT_SECRET"],
)
youtube = build("youtube", "v3", credentials=creds)
youtube.videos().update(
    part="status",
    body={"id": meta["yt_video_id"], "status": {"privacyStatus": "public"}},
).execute()
yt_link = f"https://youtu.be/{meta['yt_video_id']}"
print("YouTube ভিডিও Public করা হয়েছে:", yt_link)

# ৩. Facebook Page-এ (Atia's Learning World) আপলোড করা
fb_url = f"https://graph-video.facebook.com/v21.0/{os.environ['FB_PAGE_ID']}/videos"
with open("final_video.mp4", "rb") as vf:
    fb_res = requests.post(
        fb_url,
        files={"source": vf},
        data={
            "access_token": os.environ["FB_ACCESS_TOKEN"],
            "title": meta["title"],
            "description": meta["description"],
        },
    )
print("Facebook রেসপন্স:", fb_res.text)

# ৪. ফোনে কনফার্মেশন পাঠানো
requests.post(
    "https://ntfy.sh",
    json={
        "topic": os.environ["NTFY_TOPIC"],
        "title": "পাবলিশ সম্পন্ন হয়েছে!",
        "message": f"YouTube (Public): {yt_link}\nFacebook Page: আপলোড স্ট্যাটাস {fb_res.status_code}",
        "actions": [{"action": "view", "label": "YouTube-এ দেখুন", "url": yt_link}],
    },
)
