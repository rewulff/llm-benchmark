#!/usr/bin/env bash
# MTP-Tiefen-A/B fuer Qwen4-35B-A3B-oQ4e-mtp (MoE, Lightning MTP).
#
# Fragestellung: Der MTP-Head arbeitet zu ~83 % auf d1 (Tiefenverteilung aus
# 2409 Zyklen, 01.-09.12.). Der adaptive Regler waehlt korrekt nach Score —
# die Frage ist, ob der HEAD zu schwach ist, damit d2/d3 scoren.
# Test: feste Tiefe erzwingen (2/3/4) und Acceptance + tok/cycle messen.
#
# Variiert wird AUSSCHLIESSLICH mtp_fixed_depth. Prompt, Sampling, Kontext
# bleiben identisch. Nonce im Prompt verhindert Prefix-Cache-Treffer
# (sonst misst man den Cache, nicht den MTP-Pfad).
#
# Auswertung aus den MTP-Logzeilen, die zwischen den Settings-Wechseln
# entstanden sind (Log-Offset je Stufe) — keine Vermischung mit Altlasten.
#
# Nutzung: REPS=6 TOKENS=700 ./mtp_depth_ab.sh
set -uo pipefail

MID='Qwen4-35B-A3B-oQ4e-mtp'
REPS="${REPS:-6}"
TOKENS="${TOKENS:-700}"
LOG="$HOME/.omlx/logs/server.log"
OUT="${OUT:-/tmp/mtp_ab}"

log() { echo "[$(date +%H:%M:%S)] $*"; }

log "warte auf freie Maschine"
while pgrep -f "run_king_matrix.py" >/dev/null \
   || pgrep -f "mtp_depth_ab.sh" | grep -qv "$$"; do
  sleep 10
done
log "frei"

settings_put() {  # $1=json-payload  $2=beschreibung
  python3 - "$MID" "$1" "$2" <<'PY'
import json,os,sys,urllib.request,http.cookiejar
key=os.environ['OMLX_API_KEY']; mid,payload,desc=sys.argv[1],json.loads(sys.argv[2]),sys.argv[3]
cj=http.cookiejar.CookieJar(); op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
op.open(urllib.request.Request('http://127.0.0.1:1235/admin/api/login',
    data=json.dumps({'api_key':key}).encode(),headers={'Content-Type':'application/json'},method='POST'))
r=op.open(urllib.request.Request(f'http://127.0.0.1:1235/admin/api/models/{mid}/settings',
    data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'},method='PUT'))
s=json.loads(r.read()); s=s.get('settings',s)
print(f'  {desc}: mtp_fixed_depth={s.get("mtp_fixed_depth")} mtp_enabled={s.get("mtp_enabled")}',flush=True)
PY
}

# --- Messung: n Requests mit frischem Nonce --------------------------------
measure() {  # $1=label  $2=nonce-seed
  python3 - "$MID" "$1" "$2" "$REPS" "$TOKENS" <<'PY'
import json,os,sys,time,urllib.request
mid,label,seed,reps,tokens=sys.argv[1],sys.argv[2],sys.argv[3],int(sys.argv[4]),int(sys.argv[5])
key=os.environ['OMLX_API_KEY']
out=[]
for i in range(reps):
    nonce=f'STAGE1-{label}-{seed}-{i}-{int(time.time()*1000)}'
    body={'model':mid,'messages':[{'role':'user','content':
        f'Write a detailed technical explanation of speculative decoding in LLMs. '
        f'Cover draft acceptance, verification, and throughput. '
        f'Include concrete numbers. Unique marker: {nonce}'}],
        'max_tokens':tokens,'temperature':1.0,'top_p':0.95,'top_k':20}
    req=urllib.request.Request(f'http://127.0.0.1:1235/v1/chat/completions',
        data=json.dumps(body).encode(),
        headers={'Content-Type':'application/json','Authorization':f'Bearer {key}'})
    t0=time.time()
    try:
        with urllib.request.urlopen(req,timeout=900) as r:
            d=json.loads(r.read())
        dt=time.time()-t0
        u=d.get('usage',{}); comp=u.get('completion_tokens',0)
        out.append({'rep':i,'completion_tokens':comp,'duration_s':round(dt,2),
                    'tok_s':round(comp/dt,2) if dt else 0,
                    'finish':d.get('choices',[{}])[0].get('finish_reason')})
    except Exception as e:
        out.append({'rep':i,'error':str(e)[:160]})
    print(f'  [{label}] rep{i}: {out[-1]}',flush=True)
json.dump({'label':label,'seed':seed,'reps':out},open(f'/tmp/mtp_ab_{label}_{seed}.json','w'),indent=1)
PY
}

# --- Auswertung: nur MTP-Zeilen ab Log-Offset ------------------------------
report() {  # $1=label  $2=offset (Zeilennummer, ab der gezaehlt wird)
  python3 - "$1" "$2" <<'PY'
import re,sys
label=sys.argv[1]; off=int(sys.argv[2])
pat=re.compile(r"accept=(\d+)/(\d+) \(([\d.]+)%\)")
tpc=re.compile(r"tok/cycle=([\d.]+)")
depth=re.compile(r"depth\[([^\]]+)\]")
from collections import Counter
rows=[]; dc=Counter()
with open('/Users/rwu/.omlx/logs/server.log',errors='ignore') as fh:
    for i,line in enumerate(fh):
        if i < off: continue
        if 'MTP[' not in line: continue
        m=pat.search(line)
        t=tpc.search(line)
        if not m or not t: continue
        rows.append((int(m.group(1)),int(m.group(2)),float(m.group(3)),float(t.group(1))))
        d=depth.search(line)
        if d:
            for part in d.group(1).split(','):
                if '=' in part:
                    k,v=part.split('='); dc[k.strip()]+=int(v.split('/')[1]) if '/' in v else 0
if not rows:
    print(f'  {label}: KEINE MTP-Zeilen'); sys.exit(0)
a=sum(r[0] for r in rows); b=sum(r[1] for r in rows)
s=sum(dc.values())
dist=' '.join(f'{k}={100*v/s:.0f}%' for k,v in sorted(dc.items())) if s else '(keine Tiefen-Daten)'
print(f'  {label}: n={len(rows)} acceptance={100*a/b:.1f}% ({a}/{b}) '
      f'tok/cycle={sum(r[3] for r in rows)/len(rows):.2f} | {dist}',flush=True)
PY
}

run_stage() {  # $1=label  $2=depth-json  $3=beschreibung
  local label="$1" depth="$2" desc="$3"
  log "--- $desc"
  settings_put "$depth" "$desc"
  sleep 8
  local off; off=$(( $(wc -l < "$LOG") + 1 ))
  measure "$label" "$label"
  report "$label" "$off"
}

run_stage "adaptive" '{"mtp_enabled":true,"mtp_fixed_depth":null}' "REFERENZ: adaptiv (Ausgangszustand)"
for D in 2 3 4; do
  run_stage "d$D" "{\"mtp_enabled\":true,\"mtp_fixed_depth\":$D}" "mtp_fixed_depth=$D"
done

log "=== zuruecksetzen auf Ausgangszustand (adaptiv) ==="
settings_put '{"mtp_enabled":true,"mtp_fixed_depth":null}' "reset-adaptiv"
sleep 8
log "MTP-TIEFEN-A/B FERTIG — Rohdaten: /tmp/mtp_ab_*.json"
