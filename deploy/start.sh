#!/bin/sh
# Starts the assistant on Railway.
# 1. If the volume is empty and a saved copy of the cases came with this upload (/app/restore/data.tgz), unpack it ONCE.
#    It is never unpacked over an existing database, so a redeploy can never overwrite the cases.
# 2. It does NOTHING with email until the Railway variable GO_AHEAD is "yes". That is set by hand, only after the copied cases have been
#    checked, so the assistant can never answer old emails or start with an empty memory.
# 3. If the assistant ever stops, it is restarted here after 30 seconds, so Railway's limit on automatic restarts is never reached.
mkdir -p /data /data/logs
python -u /app/deploy/diagnose.py reach
if [ ! -f /data/assistant.db ] && [ -f /app/restore/data.tgz ]; then
  echo "restoring the saved cases into the empty volume"
  tar -xzf /app/restore/data.tgz -C /data && echo "restore finished"
fi
python -u /app/deploy/diagnose.py data /data
if [ "$GO_AHEAD" != "yes" ]; then
  echo "waiting: GO_AHEAD is not set, so the assistant is NOT checking any email"
  while true; do sleep 3600; done
fi
echo "GO_AHEAD is set: starting the assistant"
while true; do
  python -u -m app.main
  echo "assistant stopped (exit code $?); restarting in 30 seconds"
  sleep 30
done
