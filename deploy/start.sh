#!/bin/sh
# Starts the assistant on Railway.
# 1. It does NOTHING until the file /data/.verified exists. That file is only created by hand, after the saved cases have been copied
#    to this volume and checked, so the copy can never answer old emails or start with an empty memory.
# 2. If the assistant ever stops, it is restarted here after 30 seconds, so Railway's limit on automatic restarts is never reached.
mkdir -p /data /data/logs
echo "waiting for /data/.verified (the assistant is not checking any email yet)"
while [ ! -f /data/.verified ]; do sleep 5; done
echo "go-ahead file found: starting the assistant"
while true; do
  python -u -m app.main
  echo "assistant stopped (exit code $?); restarting in 30 seconds"
  sleep 30
done
