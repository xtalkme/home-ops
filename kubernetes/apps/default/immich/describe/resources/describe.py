"""Give photos without a description one in Dutch, written by the local model.

For every Immich API key (IMMICH_API_KEY_<name>): list that user's own photos,
newest first, and describe those with an empty description. The users take
turns. Never replaces a description, and never deletes anything.
"""

import base64
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from PIL import Image

IMMICH = os.environ["IMMICH_URL"].rstrip("/") + "/api"
MODEL_URL = os.environ["MODEL_URL"].rstrip("/") + "/chat/completions"
MODEL = os.environ["MODEL"]
MODEL_KEY = os.environ["MODEL_API_KEY"]
DEADLINE = time.monotonic() + float(os.environ["MAX_HOURS"]) * 3600
# Photos per run, 0 for no limit
LIMIT = int(os.environ.get("MAX_PHOTOS") or 0)
PREFIX = "AI: "
KEY_ENV = "IMMICH_API_KEY_"
# Longest side: bigger is much slower and hardly better
MAX_SIDE = 640
# In a row: then Immich or the model is down, not one photo broken
MAX_FAILURES = 10
MAX_WORDS = 25
MAX_SENTENCES = 2
# New texts per photo when the check rejects one. The model does not correct its
# own text: that gave new mistakes
MAX_TRIES = 3
# Common in English descriptions and not a Dutch word. Loanwords that Dutch uses
# as well, such as selfie and baby, are fine
ENGLISH = """
and background beach behind bike birthday black blue boy boys building chair child
children city couple dress family flowers front girl girls glasses grass green group
hair hat holding house kitchen lake looking next outside people person photo picture
playing river sitting sky smiling snow standing street sunset table the their these they
this toddler tree trees two walking wall wearing while white window with woman women
wooden yellow young
"""

PROMPT = (
    "Beschrijf deze foto in het Nederlands, zodat iemand hem later kan "
    "terugzoeken. Schrijf één korte zin, of hooguit twee, samen niet meer dan "
    "25 woorden. Noem alleen de hoofdzaak: wie of wat, wat er gebeurt en waar, "
    "met hooguit één kenmerkend detail. Laat bijzaken en de achtergrond weg. "
    "Neem geen tekst over van kleding, borden, schermen of verpakkingen. Laat "
    "weg wat je niet zeker ziet. Raad geen namen, plaatsnamen of relaties "
    "tussen mensen. Schrijf foutloos en gewoon Nederlands: gebruik de en het "
    "goed, schrijf samenstellingen aan elkaar en gebruik geen Engelse woorden. "
    "Geef alleen de omschrijving."
)


class RejectedText(Exception):
    """The model answered, but no text passed the check."""


def request(url, headers, body=None, method=None, timeout=60):
    data = None if body is None else json.dumps(body).encode()
    if data:
        headers = {**headers, "Content-Type": "application/json"}
    req = urllib.request.Request(url, data, headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read()


class User:
    def __init__(self, name, key):
        self.name = name
        self.headers = {"x-api-key": key, "Accept": "application/json"}
        self.id = self.api("/users/me")["id"]
        self.todo = self.list_photos()

    def api(self, path, body=None, method=None):
        return json.loads(request(IMMICH + path, self.headers, body, method) or "null")

    def list_photos(self):
        ids, cursor = [], None
        while True:
            body = {"filter": {"type": {"eq": "IMAGE"}}, "size": 1000, "withExif": True}
            if cursor:
                body["cursor"] = cursor
            page = self.api("/search/metadata", body)["assets"]
            # The search also returns photos that a partner shares
            ids += [a["id"] for a in page["items"] if self.wanted(a)]
            cursor = page["nextCursor"]
            if not cursor:
                return iter(ids)

    def wanted(self, asset):
        description = (asset.get("exifInfo") or {}).get("description") or ""
        return asset["ownerId"] == self.id and not asset["isTrashed"] and not description.strip()

    def people(self, asset_id):
        """First names with the place of the face, from left to right."""
        found = []
        for face in self.api(f"/faces?id={asset_id}"):
            person = face.get("person") or {}
            name = (person.get("name") or "").split()
            if not name or person.get("isHidden") or not face["imageWidth"] or not face["imageHeight"]:
                continue
            x = (face["boundingBoxX1"] + face["boundingBoxX2"]) * 50 // face["imageWidth"]
            y = (face["boundingBoxY1"] + face["boundingBoxY2"]) * 50 // face["imageHeight"]
            found.append((x, y, name[0]))
        return sorted(found)

    def describe(self, asset_id):
        """False when the photo no longer needs a description."""
        preview = request(f"{IMMICH}/assets/{asset_id}/thumbnail?size=preview", {**self.headers, "Accept": "*/*"})
        text = write_text(shrink(preview), self.people(asset_id))
        # Someone may have written one, or deleted the photo, since the listing
        if not self.wanted(self.api(f"/assets/{asset_id}")):
            return False
        self.api(f"/assets/{asset_id}", {"description": PREFIX + text}, "PATCH")
        return True


def shrink(data):
    image = Image.open(io.BytesIO(data)).convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88)
    return base64.b64encode(out.getvalue()).decode()


def ask_model(image, people):
    prompt = PROMPT
    if people:
        places = "; ".join(f"{name} ({x}% van links, {y}% van boven)" for x, y, name in people)
        prompt += (
            "\n\nGezichtsherkenning vond deze personen (plek van het gezicht, in "
            f"procenten vanaf links en vanaf boven): {places}. Gebruik deze "
            'voornamen in plaats van "een vrouw" of "een kind". Noem iemand die '
            "hier niet bij staat zonder naam. Noem de percentages niet."
        )
    content = [
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image}"}},
        {"type": "text", "text": prompt},
    ]
    body = {
        "model": MODEL,
        "temperature": 0.2,
        "max_tokens": 1200,
        "messages": [{"role": "user", "content": content}],
    }
    headers = {"Authorization": f"Bearer {MODEL_KEY}"}
    choice = json.loads(request(MODEL_URL, headers, body, timeout=180))["choices"][0]
    text = " ".join((choice["message"].get("content") or "").split())
    if choice["finish_reason"] != "stop" or not text:
        raise ValueError(f"no complete answer ({choice['finish_reason']})")
    return text


def problem(text, names):
    """Why the text is not good enough, or None. Never holds the text itself."""
    words = re.findall(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", text)
    if len(words) > MAX_WORDS:
        return "too many words"
    # A new sentence starts with a capital, so "o.a. een hond" is not an end
    ends = re.finditer(r"[.!?]+(?:\s+(\S)|\s*$)", text)
    if sum(end[1] is None or end[1].isupper() for end in ends) > MAX_SENTENCES:
        return "too many sentences"
    # Boy is also a Dutch first name
    if {word.lower() for word in words} & (set(ENGLISH.split()) - {name.lower() for name in names}):
        return "English words"
    return None


def write_text(image, people):
    names = [name for _, _, name in people]
    for _ in range(MAX_TRIES):
        text = ask_model(image, people)
        reason = problem(text, names)
        if reason is None:
            return text
    raise RejectedText(reason)


def main():
    users = []
    for env, key in sorted(os.environ.items()):
        if env.startswith(KEY_ENV) and key.strip():
            users.append(User(env.removeprefix(KEY_ENV).lower(), key.strip()))
    if not users:
        sys.exit("No Immich API key set")

    done = {user.name: 0 for user in users}
    failed = rejected = in_a_row = 0
    while users and time.monotonic() < DEADLINE and not (LIMIT and sum(done.values()) >= LIMIT):
        user = users.pop(0)
        asset_id = next(user.todo, None)
        if asset_id is None:
            print(f"{user.name}: every photo has a description", flush=True)
            continue
        users.append(user)
        try:
            done[user.name] += user.describe(asset_id)
            in_a_row = 0
        except RejectedText as error:
            # Immich and the model work. The photo gets another chance next night
            print(f"{user.name}: {asset_id} rejected: {error}", flush=True)
            rejected += 1
            in_a_row = 0
        except (OSError, ValueError, KeyError) as error:
            # The asset ID only: no names or descriptions in the logs
            print(f"{user.name}: {asset_id} skipped: {type(error).__name__}: {error}", flush=True)
            failed += 1
            in_a_row += 1
            if in_a_row >= MAX_FAILURES:
                sys.exit(f"Stopped after {in_a_row} failures in a row; described: {done}")
    print(f"Described: {done}, rejected: {rejected}, skipped: {failed}", flush=True)


if __name__ == "__main__":
    main()
