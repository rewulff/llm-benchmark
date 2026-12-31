import json,os,re,sys,urllib.request,urllib.error
K=[l.partition('=')[2].strip().strip('"\' ') for l in open(os.path.expanduser('~/.config/omlx/.env')) if l.startswith('OMLX_API_KEY')][0]
def api(p,b=None,t=120):
    r=urllib.request.Request('http://127.0.0.1:1235'+p,json.dumps(b).encode() if b is not None else None,{'Authorization':'Bearer '+K,'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(r,timeout=t) as a: return json.load(a)
    except urllib.error.HTTPError as e: return {'HTTP':e.code,'body':e.read()[:300].decode('utf8','replace')}
if __name__=='__main__':
    ids=[m['id'] for m in api('/v1/models').get('data',[])]
    print([i for i in ids if any(w in i for w in ('LFM3','MiniCPM5','Bonsai','Bolt','gemma-4-12B','Marlin','Qwen3.5-9B','Ministral'))],len(ids))
