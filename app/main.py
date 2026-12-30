"""Runs on the broker's laptop: checks the inbox every minute and shows a small status page."""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from . import config, store
from .agentmail import AgentMail
from .log import log, reason_from
from . import approval
from .pipeline import handle, retry_unreplied, notify_failure

STATE = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "last_check": None, "last_result": None}


class Status(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(STATE, indent=2).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def check_once(client, db, owner):
    try:
        items = client.list_messages(limit=50)
        log("check-inbox", True)
    except Exception as e:
        log("check-inbox", False, reason_from(e))
        STATE["last_result"] = "FAILED"
        return
    retry_unreplied(client, db, owner)
    for item in reversed(items):  # oldest first
        handle(client, db, owner, item)
    approval.process_pending(client, db, owner)
    STATE["last_result"] = "OK"


def main():
    key = config.get("AGENTMAIL_API_KEY")
    inbox = config.get("AGENTMAIL_INBOX_ID")
    owner = config.get("OWNER_EMAIL")
    client, db = AgentMail(key, inbox), store.connect()
    srv = HTTPServer(("127.0.0.1", config.STATUS_PORT), Status)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Assistant running. Status page: http://127.0.0.1:{config.STATUS_PORT}")
    if os.environ.get("QUIET_STARTUP") != "yes":   # on Railway the address is kept out of the logs
        print(f"Inbox address to forward to: {inbox}")
    log("startup", True)
    while True:
        STATE["last_check"] = time.strftime("%Y-%m-%d %H:%M:%S")
        check_once(client, db, owner)
        time.sleep(config.POLL_SECONDS)


if __name__ == "__main__":
    main()
