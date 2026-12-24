"""Hermes' voice: turns a text file into a WAV file with ai/supertonic.

Usage: speak.py <text file> <wav file> <voice>
"""

import json
import sys
import urllib.request

text_path, output_path, voice = sys.argv[1:]
with open(text_path, encoding="utf-8") as file:
    body = {"text": file.read(), "voice": voice, "lang": "nl", "response_format": "wav"}
request = urllib.request.Request(
    "http://supertonic.ai.svc.cluster.local:7788/v1/tts",
    json.dumps(body).encode(),
    {"Content-Type": "application/json"},
)
with urllib.request.urlopen(request, timeout=110) as response, open(output_path, "wb") as file:
    file.write(response.read())
