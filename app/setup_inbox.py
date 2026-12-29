"""Creates the one inbox (safe to run twice) and saves its address in .env.
Run:  .venv/bin/python -m app.setup_inbox   (after you put your key in .env)"""
from . import config
from .agentmail import AgentMail

key = config.get("AGENTMAIL_API_KEY")
inbox = AgentMail(key).create_inbox("insurance-submission-assistant-v1")
addr = inbox.get("inbox_id") or inbox.get("email")
config.set_in_env_file("AGENTMAIL_INBOX_ID", addr)
print("Inbox ready. Forward emails to:", addr)
