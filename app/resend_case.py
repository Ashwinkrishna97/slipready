"""Re-run one existing case with the current rules and email ONE corrected reply to the broker only.
Run:  .venv/bin/python -m app.resend_case 3     (stop the app first so only one thing uses the database)"""
import sys
from . import config, store
from .agentmail import AgentMail
from .pipeline import resend_corrected

case_no = int(sys.argv[1])
client = AgentMail(config.get("AGENTMAIL_API_KEY"), config.get("AGENTMAIL_INBOX_ID"))
print(resend_corrected(client, store.connect(), config.get("OWNER_EMAIL"), case_no))
