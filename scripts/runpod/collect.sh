#!/bin/bash
# On the laptop: wait for one half of the training, copy its results here and check the copy.
#     bash scripts/runpod/collect.sh <fold> <address> <port> [last]
# With "last", the pod is then told that everything is collected, and stops itself (job.sh).
fold=$1 address=$2 port=$3 last=$4
cd "$(dirname "$0")/../.."
options="-i $HOME/.ssh/cxr_runpod -o IdentitiesOnly=yes -o ConnectTimeout=20 -o UserKnownHostsFile=$HOME/.ssh/cxr_known_hosts"
pod() { ssh $options -p "$port" "root@$address" "$@"; }
from=/workspace/detector/fold$fold to=data/detector/fold$fold
misses=0
while true; do
  state=$(pod "[ -e $from/asked.json ] && echo done || grep -o 'end, exit code [0-9]*' /workspace/logs/train.log || echo busy") || state=away
  [ "$state" = done ] && break
  case $state in
    away) misses=$((misses + 1)); [ $misses -ge 15 ] && echo "the pod has not answered for 15 minutes" && exit 1 ;;
    busy) misses=0 ;;
    *) echo "the job is over without this half: $state"; pod "tail -5 /workspace/logs/train.log"; exit 1 ;;
  esac
  sleep 60
done
mkdir -p "$to"
files="best.pt history.json asked.json"
for try in 1 2 3; do
  for file in $files; do scp -q $options -P "$port" "root@$address:$from/$file" "$to/"; done
  pod "cd $from && sha256sum $files" > "$to/SHA256SUMS" && (cd "$to" && sha256sum -c SHA256SUMS) && good=1 && break
done
[ -n "$good" ] || { echo "the copy is not the same as the original"; exit 1; }
if [ "$last" = last ]; then
  scp -q $options -P "$port" "root@$address:/workspace/logs/train.log" data/detector/train.log
  pod "touch /workspace/COLLECTED"
fi
echo "half $fold is here"
