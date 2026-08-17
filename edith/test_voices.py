"""Lista le voci ElevenLabs disponibili"""
import os
from dotenv import load_dotenv
load_dotenv()

import urllib.request, json

key = os.getenv("ELEVENLABS_API_KEY")
req = urllib.request.Request(
    "https://api.elevenlabs.io/v1/voices",
    headers={"xi-api-key": key}
)
with urllib.request.urlopen(req) as r:
    data = json.loads(r.read())

print(f"{'NOME':<30} {'ID':<25} {'CATEGORIA'}")
print("-" * 75)
for v in data["voices"]:
    nome = v["name"]
    vid  = v["voice_id"]
    cat  = v.get("category", "")
    print(f"{nome:<30} {vid:<25} {cat}")
