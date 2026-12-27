import os
import glob
import json
import asyncio
import textwrap
import requests
import edge_tts
from PIL import Image, ImageDraw, ImageFont
from google import genai
from google.genai import types
from moviepy import ImageClip, AudioFileClip, concatenate_videoclips
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# ১. topics.txt থেকে আজকের টপিক নেওয়া
with open("topics.txt", "r", encoding="utf-8") as f:
    topics = [line.strip() for line in f if line.strip()]

if not topics:
    print("topics.txt-এ কোনো টপিক নেই! নতুন টপিক যোগ করুন।")
    exit(0)

current_topic = topics[0]
remaining_topics = topics[1:]
print(f"আজকের টপিক: {current_topic}")

# ২. Gemini AI দিয়ে টিচিং স্ক্রিপ্ট তৈরি
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
prompt = f"""
You are an expert teacher creating a short educational video on: "{current_topic}".
Create a 4-slide teaching script in clear, natural Bengali (use simple English terms where helpful).
Return ONLY valid JSON in this exact format:
{{
  "video_title": "Catchy YouTube/FB title in Bengali (max 70 chars)",
  "video_description": "Helpful video description with 3-4 hashtags",
  "slides": [
    {{
      "heading": "Short Slide Title (max 5 words)",
      "bullet_points": ["Point 1 (short)", "Point 2 (short)"],
      "narration": "2 to 3 natural spoken sentences in Bengali explaining this slide clearly."
    }}
  ]
}}
"""

response = client.models.generate_content(
    model="gemini-2.5-flash",
    contents=prompt,
    config=types.GenerateContentConfig(response_mime_type="application/json"),
)
script_data = json.loads(response.text)

# ৩. বাংলা ভয়েসওভার তৈরি (Edge-TTS)
async def make_audio(text, filename):
    communicate = edge_tts.Communicate(text, "bn-BD-NabanitaNeural")
    await communicate.save(filename)

# ৪. সিস্টেমে বাংলা ফন্ট খুঁজে বের করা
def find_bengali_font():
    patterns = [
        "/usr/share/fonts/**/NotoSansBengali-Bold.ttf",
        "/usr/share/fonts/**/NotoSansBengali-Regular.ttf",
        "/usr/share/fonts/**/Lohit-Bengali.ttf",
        "/usr/share/fonts/**/*Bengali*.ttf",
    ]
    for pattern in patterns:
        matches = glob.glob(pattern, recursive=True)
        if matches:
            return matches[0]
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

FONT_PATH = find_bengali_font()
print("ব্যবহৃত ফন্ট:", FONT_PATH)

def create_slide_image(heading, bullets, out_path):
    W, H = 1280, 720
    img = Image.new("RGB", (W, H), color=(18, 24, 38))
    draw = ImageDraw.Draw(img)

    draw.rectangle([(0, 0), (W, 130)], fill=(37, 99, 235))
    title_font = ImageFont.truetype(FONT_PATH, 42)
    body_font = ImageFont.truetype(FONT_PATH, 32)

    draw.text((60, 40), heading, font=title_font, fill=(255, 255, 255))

    y_pos = 195
    for bullet in bullets:
        wrapped = textwrap.wrap(f"• {bullet}", width=48)
        for line in wrapped:
            draw.text((70, y_pos), line, font=body_font, fill=(226, 232, 240))
            y_pos += 50
        y_pos += 24

    img.save(out_path)

# ৫. ভিডিও রেন্ডার করা (MoviePy v2)
clips = []
for i, slide in enumerate(script_data["slides"]):
    audio_file = f"slide_{i}.mp3"
    img_file = f"slide_{i}.png"

    asyncio.run(make_audio(slide["narration"], audio_file))
    create_slide_image(slide["heading"], slide["bullet_points"], img_file)

    audio_clip = AudioFileClip(audio_file)
    img_clip = ImageClip(img_file).with_duration(audio_clip.duration).with_audio(audio_clip)
    clips.append(img_clip)

final_video = concatenate_videoclips(clips, method="compose")
output_file = "final_video.mp4"
final_video.write_videofile(output_file, fps=24, codec="libx264", audio_codec="aac")

# ৬. YouTube-এ Unlisted হিসেবে আপলোড
creds = Credentials(
    token=None,
    refresh_token=os.environ["YT_REFRESH_TOKEN"],
    token_uri="https://oauth2.googleapis.com/token",
    client_id=os.environ["YT_CLIENT_ID"],
    client_secret=os.environ["YT_CLIENT_SECRET"],
)
youtube = build("youtube", "v3", credentials=creds)
body = {
    "snippet": {
        "title": script_data["video_title"][:95],
        "description": script_data["video_description"],
        "categoryId": "27",
    },
    "status": {"privacyStatus": "unlisted"},
}
media = MediaFileUpload(output_file, chunksize=-1, resumable=True)
yt_res = youtube.videos().insert(part="snippet,status", body=body, media_body=media).execute()
yt_video_id = yt_res["id"]
yt_link = f"https://youtu.be/{yt_video_id}"
print("YouTube Unlisted আপলোড সফল:", yt_link)

# ৭. Approve-এর জন্য মেটাডেটা সেভ ও topics.txt আপডেট
meta = {
    "yt_video_id": yt_video_id,
    "title": script_data["video_title"],
    "description": script_data["video_description"],
    "topic": current_topic,
}
with open("pending_meta.json", "w", encoding="utf-8") as f:
    json.dump(meta, f, ensure_ascii=False, indent=2)

with open("topics.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(remaining_topics) + ("\n" if remaining_topics else ""))

# ৮. ntfy অ্যাপে বাটনসহ প্রিভিউ নোটিফিকেশন পাঠানো
repo = os.environ["GITHUB_REPOSITORY"]
requests.post(
    "https://ntfy.sh",
    json={
        "topic": os.environ["NTFY_TOPIC"],
        "title": f"নতুন ভিডিও রেডি: {script_data['video_title'][:50]}",
        "message": f"টপিক: {current_topic}\nYouTube-এ Unlisted আপলোড হয়েছে। দেখে পছন্দ হলে Approve করুন!",
        "actions": [
            {"action": "view", "label": "ভিডিও দেখুন", "url": yt_link},
            {
                "action": "view",
                "label": "Approve করুন",
                "url": f"https://github.com/{repo}/actions/workflows/publish.yml",
            },
        ],
    },
)
