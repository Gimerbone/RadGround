#!/bin/bash
# On the pod: run a command with a time limit, then stop the pod whatever happened.
#     nohup bash scripts/runpod/job.sh <name> <hours> <command ...> > /dev/null 2>&1 &
# After the command the pod waits until the results are copied (someone creates
# /workspace/COLLECTED), but never longer than WAIT_MINUTES.
# The pod's own stop time (stopAt) is the second line of defence.
name=$1 hours=$2
shift 2
work=${WORK:-/workspace}
log=$work/logs/$name.log
mkdir -p "$work/logs"
rm -f "$work/COLLECTED"
# Only the main process knows the pod's number and its key. Never print them.
while IFS= read -r -d '' pair; do
  case $pair in RUNPOD_POD_ID=* | RUNPOD_API_KEY=*) export "${pair?}" ;; esac
done < /proc/1/environ
cd /root/cxr 2>/dev/null || cd /
export OMP_NUM_THREADS=4
note() { echo "$(date -u +%FT%TZ) $*" >> "$log"; }
note "start: $*"
timeout --signal=INT --kill-after=300 "${hours}h" "$@" >> "$log" 2>&1
note "end, exit code $?"
sync
for _ in $(seq $((${WAIT_MINUTES:-20} * 6))); do
  [ -e "$work/COLLECTED" ] && break
  sleep 10
done
note "stopping the pod"
sync
runpodctl pod stop "$RUNPOD_POD_ID" >> "$log" 2>&1 || runpodctl stop pod "$RUNPOD_POD_ID" >> "$log" 2>&1
note "stop asked, exit code $?"
