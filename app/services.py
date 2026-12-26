"""Read-only integrations. No arbitrary URLs, no navigation of message links."""

import base64
import json
import os
import re
import time
from datetime import UTC, datetime
from email import message_from_bytes, policy
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

import httpx

from . import invite
from .materials import request_for
from .store import enqueue, get, put

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ignore = 0
        self.tokens = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "blockquote", "head"):
            self.ignore += 1
        if tag in ("p", "br", "div", "li"):
            self.tokens.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "blockquote", "head"):
            self.ignore = max(0, self.ignore - 1)

    def handle_data(self, data):
        if not self.ignore:
            self.tokens.append(data)


def parts(email):
    """Every part of the mail itself. A forwarded mail inside it stays closed."""
    yield email
    for part in email.iter_parts():
        if part.get_content_maintype() != "message":
            yield from parts(part)


def calendar(part):
    """The events of an .ics part, or an empty list when it is none or cannot be read."""
    name = (part.get_filename() or "").lower()
    if part.get_content_type() not in ("text/calendar", "application/ics") and not name.endswith(".ics"):
        return []
    data = part.get_payload(decode=True) or b""
    return invite.events(data.decode("utf-8", "replace")) if len(data) <= invite.LIMIT else []


def decode(raw):
    email = message_from_bytes(base64.urlsafe_b64decode(raw["raw"] + "==="), policy=policy.default)
    body = email.get_body(preferencelist=("plain", "html"))
    text = ""
    attachments = []
    if body:
        text = body.get_content()
        if body.get_content_type() == "text/html":
            parser = Text()
            parser.feed(text)
            text = "".join(parser.tokens)
    for part in email.iter_attachments():
        item = {"name": part.get_filename() or "未命名", "state": "unreadable"}
        if part.get_content_type() == "text/plain":
            try:
                value = part.get_content()
                if len(value) <= 32000:
                    item.update(state="readable", text=value)
            except (LookupError, UnicodeError):
                pass
        elif calendar(part):
            item["state"] = "readable"
        attachments.append(item)
    # Google and Outlook put the invitation beside the text, often without listing it as an attachment.
    booked = invite.summarize([e for part in parts(email) for e in calendar(part)])
    return {
        "id": raw["id"],
        "thread_id": raw["threadId"],
        "received_at": datetime.fromtimestamp(int(raw["internalDate"]) / 1000, UTC).isoformat(),
        "subject": str(email.get("subject", "")),
        "sender": str(email.get("from", "")),
        "body": text.strip(),
        "attachments": attachments,
        **({"calendar": booked} if booked else {}),
    }


WAITS = (10, 25, 60)  # seconds to wait each time Gmail asks to slow down
PAUSE = 1.0  # seconds between two full messages, well inside the limit of about 100 a minute


def busy(resp):
    """Told to slow down, or a passing server fault. A refused permission is neither."""
    return resp.status_code in (429, 500, 502, 503) or (resp.status_code == 403 and "ateLimitExceeded" in resp.text)


class Gmail:
    ready = 0.0  # when the next full message may be read

    def __init__(self, token_path):
        path = Path(token_path).expanduser()
        if path.stat().st_mode & 0o077:
            raise PermissionError("OAuth 文件须为 600")
        token = json.loads(path.read_text())
        if token["scopes"] != [SCOPE]:
            raise PermissionError("仅限 gmail.readonly")
        form = {k: token[k] for k in ("client_id", "client_secret", "refresh_token")}
        with httpx.Client(timeout=25, trust_env=False) as client:
            reply = client.post(
                "https://oauth2.googleapis.com/token",
                data=dict(form, grant_type="refresh_token"),
            )
        if reply.status_code == 400 and "invalid_grant" in reply.text:
            raise SignInNeeded()
        response = reply.raise_for_status().json()
        if response.get("scope", SCOPE) != SCOPE:
            raise PermissionError("scope")
        self.headers = {"Authorization": "Bearer " + response["access_token"]}
        # One sync makes dozens of API calls: reuse one HTTP/1.1 keep-alive connection and skip the repeated TLS handshakes
        self.client = httpx.Client(timeout=25, trust_env=False, headers=self.headers)

    def close(self):
        self.client.close()

    def __call__(self, path, **params):
        # Read politely, and wait when told to. Waiting here instead of failing keeps a
        # first sync whole, so mail is still handled oldest first.
        if path.startswith("messages/"):
            time.sleep(max(0, self.ready - time.monotonic()))
            self.ready = time.monotonic() + PAUSE
        for wait in (*WAITS, None):
            resp = self.client.get("https://gmail.googleapis.com/gmail/v1/users/me/" + path, params=params)
            if wait is None or not busy(resp):
                break
            asked = resp.headers.get("retry-after", "")
            time.sleep(min(120, max(wait, int(asked) if asked.isdigit() else 0)))
        if path == "history" and resp.status_code == 404:
            raise CursorExpired()
        return resp.raise_for_status().json()


class CursorExpired(Exception):
    pass


class SignInNeeded(PermissionError):
    """Google no longer accepts the saved sign-in. Only the user can renew it."""


def sync(c, api, account, label, days=30):
    profile = api("profile")
    if not account or not label or profile["emailAddress"].casefold() != account.casefold():
        raise PermissionError("请核对账号和标签")
    key = "cursor:" + account + ":" + label
    old = get(c, key)

    def pages(path, **kwargs):
        while True:
            page = api(path, **kwargs)
            yield page
            if not page.get("nextPageToken"):
                break
            kwargs["pageToken"] = page["nextPageToken"]

    def fetch(entry):
        mid = entry["id"]
        if c.execute("select 1 from messages where account=? and mid=?", (account, mid)).fetchone():
            return
        raw = api("messages/" + quote(mid, safe=""), format="raw")
        if label in raw.get("labelIds", []):
            with c:
                enqueue(c, account, decode(raw))

    cursor = profile["historyId"]
    if old:
        try:
            for page in pages("history", startHistoryId=old, labelId=label):
                for event in page.get("history", []):
                    for kind in ("messagesAdded", "labelsAdded"):
                        for item in event.get(kind, []):
                            fetch(item["message"])
                cursor = page["historyId"]
        except CursorExpired:
            old = None
            cursor = profile["historyId"]
    if not old:
        for page in pages("messages", labelIds=label, q=f"newer_than:{int(days)}d"):
            for entry in page.get("messages", []):
                fetch(entry)
    with c:
        put(c, key, cursor)
        put(c, "sync", datetime.now(UTC).isoformat())
        put(c, "sync_errors", 0)


def public_search(q):
    # Require an exact, separately maintained public company/role pair.
    approved = json.loads(os.getenv("PUBLIC_PAIRS", "[]"))
    if request_for(q, q["round"]) != q or [q["company"], q["role"]] not in approved:
        return []
    terms = [q["company"], q["role"], q["round"].replace("_", " ")]
    with httpx.Client(timeout=12, trust_env=False) as client:
        resp = client.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={"X-Subscription-Token": os.environ["BRAVE_TOKEN"]},
            params={
                "q": " ".join('"' + s + '"' for s in terms) + " interview experience",
                "text_decorations": "false",
                "count": 10,
            },
        ).raise_for_status()
    docs = []
    for item in resp.json().get("web", {}).get("results", []):
        text = item["title"] + " " + item["description"]
        if not all(re.search(r"(?<!\w)" + re.escape(s) + r"(?!\w)", text, re.IGNORECASE) for s in terms):
            continue
        docs.append(
            dict(
                q,
                id="S" + str(len(docs) + 1),
                kind="snippet",
                title=item["title"],
                excerpt=item["description"],
                url=item["url"],
                published=None,
                accessed=datetime.now(UTC).date().isoformat(),
            )
        )
    return docs
