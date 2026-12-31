#!/bin/zsh
# The teacher with Splash 1.9.3 on 127.0.0.1:8010: teacher.zsh start | stop.   About 30 GB of memory; nothing else large may be loaded. Stops only the process it started itself.
F=/tmp/finetune-teacher.pid; H=~/.cache/huggingface/hub
case $1 in
  start) splash serve --model unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M --revision 3260a77d6f04ad2a5b227b1915b6a1d148140fad --draft-model incoai/Qwen4-35B-A3B-DFlash2 \
           --draft-revision c5a9152602aa9af9165e518f1df3aa09688217fe --offline --language-only --port 8010 --no-webui --max-memory 34G --max-concurrent-requests 4 \
           --default-reasoning-effort low > /tmp/finetune-teacher.log 2>&1 & echo $! > $F
         for i in {1..90}; do curl -s -m 2 http://127.0.0.1:8010/v1/models | grep -q '"id"' && { echo "teacher ready after $i s"; exit 0; }; sleep 1; done; tail -3 /tmp/finetune-teacher.log; exit 1;;
  stop)  [[ -f $F ]] && kill $(cat $F) && while kill -0 $(cat $F) 2>/dev/null; do sleep 0.5; done; mv $F /private/tmp/delete/ 2>/dev/null; echo stopped;;
esac
