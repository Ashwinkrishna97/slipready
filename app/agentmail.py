"""Tiny AgentMail client using only the standard library. Docs: https://docs.agentmail.to"""
import json
import urllib.parse
import urllib.request

BASE = "https://api.agentmail.to/v0"

import os
import ssl
# This Python doesn't find the Mac's trusted certificates by itself, so point it at them.
_CA = "/etc/ssl/cert.pem"
CTX = ssl.create_default_context(cafile=_CA if os.path.exists(_CA) else None)


class BlockedRecipient(Exception):
    """Tried to email an address that is not on the allowed list."""


class AgentMail:
    def __init__(self, api_key, inbox_id=None):
        self.key, self.inbox = api_key, inbox_id

    def _req(self, method, path, body=None, timeout=30):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(BASE + path, data=data, method=method, headers={
            "Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            return json.loads(r.read() or b"{}")

    def create_inbox(self, client_id):
        # client_id makes this safe to retry: same id returns the same inbox
        return self._req("POST", "/inboxes", {"client_id": client_id})

    def list_messages(self, limit=50):
        return self._req("GET", f"/inboxes/{self.inbox}/messages?limit={limit}").get("messages", [])

    def get_message(self, message_id):
        mid = urllib.parse.quote(message_id, safe="")
        return self._req("GET", f"/inboxes/{self.inbox}/messages/{mid}")

    def download_attachment(self, message_id, attachment_id, max_bytes):
        mid = urllib.parse.quote(message_id, safe="")
        info = self._req("GET", f"/inboxes/{self.inbox}/messages/{mid}/attachments/{attachment_id}")
        if info.get("size", 0) > max_bytes:
            raise ValueError("attachment too large")
        with urllib.request.urlopen(info["download_url"], timeout=60, context=CTX) as r:  # signed URL, no key sent
            data = r.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("attachment too large")
        return data

    def send(self, to, subject, text, cc=None, html=None):
        from . import config
        allowed = config.allowed_recipients()
        if allowed is not None and not {to.lower(), *[c.lower() for c in (cc or [])]} <= allowed:
            raise BlockedRecipient("recipient-not-allowed")
        body = {"to": [to], "subject": subject, "text": text}
        if html:
            body["html"] = html   # the plain text above stays as the fallback version
        if cc:
            body["cc"] = cc
        return self._req("POST", f"/inboxes/{self.inbox}/messages/send", body)

    def reply(self, message_id, to, text, html=None):
        """A reply INSIDE the same conversation (same thread) as message_id. Same recipient lock as send()."""
        from . import config
        allowed = config.allowed_recipients()
        if allowed is not None and to.lower() not in allowed:
            raise BlockedRecipient("recipient-not-allowed")
        mid = urllib.parse.quote(message_id, safe="")
        body = {"to": [to], "text": text}
        if html:
            body["html"] = html
        return self._req("POST", f"/inboxes/{self.inbox}/messages/{mid}/reply", body)

    def find_sent(self, subject):
        """The newest message this inbox sent with exactly this subject (or None)."""
        for m in self.list_messages(limit=100):
            if m.get("subject") == subject and "sent" in m.get("labels", []):
                return m
        return None
