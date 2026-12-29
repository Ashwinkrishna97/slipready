"""Re-run update K of case N with the current rules; emails ONE corrected summary to the broker only.
Run:  .venv/bin/python -m app.resend_update 4 1     (stop the app first)"""
import sys
from . import approval, config, store
from .agentmail import AgentMail

client = AgentMail(config.get("AGENTMAIL_API_KEY"), config.get("AGENTMAIL_INBOX_ID"))
print(approval.resend_update(client, store.connect(), config.get("OWNER_EMAIL"), int(sys.argv[1]), int(sys.argv[2])))
