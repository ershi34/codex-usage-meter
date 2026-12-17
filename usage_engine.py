"""Local Codex usage records. Never store prompts or generate a copy of the logs."""
import io
import json
import os
import sys
from collections import namedtuple
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / 'lib'))
import zstandard

HOME = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
PRICE_FILE = BASE / 'custom_prices.json'
# USD per million: uncached input, cached input, output, 30-minute cache writes.
OPENAI = {'gpt-6.3-astra': (8, .4, 40, 10), 'gpt-6.2-sol': (2, .1, 10, 2.5)}
RATES = {**OPENAI, 'gemini-4-hydrogen': (1.5, .075, 7.5, 1.5)}
DEEP = ('deepseek-v4.1-flash', 'deepseek-v4.1-flash-1017', 'deepseek-flash')
Record = namedtuple('Record','time session turn model tier inp cached output reason total write window used')
fields = 'input_tokens cached_input_tokens output_tokens reasoning_output_tokens total_tokens cache_write_input_tokens'.split()

def rate(model, dt, custom, inp=0, tier='default'):
    m = model.lower()
    if m in custom:
        return custom[m]
    if m in DEEP:
        utc = dt.astimezone(timezone.utc)
        peak = utc.weekday()<5 and (1<=utc.hour<4 or 6<=utc.hour<10)
        return (.3,.006,1.2,.3) if peak else (.15,.003,.6,.15)
    r = RATES.get(m)
    if m in OPENAI:
        if inp>272000:
            r = (r[0]*2,r[1]*2,r[2]*1.5,r[3]*2)
        if tier in ('fast','priority'):
            r = tuple(x*2 for x in r)
    return r

def cost(rec,custom):
    r = rate(rec.model,rec.time,custom,rec.inp,rec.tier)
    if r is None:
        return None
    return (max(0,rec.inp-rec.cached-rec.write)*r[0]+rec.cached*r[1]+rec.output*r[2]+rec.write*r[3])/1e6

def counters(data):
    seq=[int(data.get(f) or 0) for f in fields]
    if not seq[4]:
        seq[4]=seq[0]+seq[2]
    return seq

class Log:
    def __init__(self,path):
        self.path=path
        self.sid=path.name.split('.jsonl')[0][-36:]
        self.model='未知'
        self.tier='default'
        self.turn=''
        self.window=0
        self.prev=[0]*6
        self.items=[]
        self.offset=0
        self.mark=None
        self.errors=0

    def line(self,raw):
        # Only decode metadata and counters, skip all response and message bodies.
        prefix=raw[:180]
        if not any(k in prefix for k in (b'"turn_context"',b'"token_count"',b'"task_started"',b'"thread_settings_applied"')):
            return
        d=json.loads(raw)
        p=d['payload']
        typ=d['type']
        if typ=='turn_context':
            self.model=p.get('model') or self.model
            self.turn=p.get('turn_id') or self.turn
            return
        if typ!='event_msg':
            return
        ev=p.get('type')
        if ev=='thread_settings_applied':
            cfg=p['thread_settings']
            self.model=cfg.get('model') or self.model
            self.tier=cfg.get('service_tier') or 'default'
        elif ev=='task_started':
            self.turn=p.get('turn_id') or d['timestamp']
            self.window=p.get('model_context_window') or 0
        elif ev=='token_count' and p.get('info'):
            info=p['info']
            dt=datetime.fromisoformat(d['timestamp']).astimezone()
            self.window=info.get('model_context_window') or self.window
            last=counters(info.get('last_token_usage') or {})
            if info.get('total_token_usage'):
                now=counters(info['total_token_usage'])
                if now[4]==self.prev[4]:
                    return
                delta=[max(0,x-y) for x,y in zip(now,self.prev)]
                usage=delta if now[4]>self.prev[4] else (last if last[4] else now)
                self.prev=now
            else:
                usage=last
            if usage[4]:
                self.items.append(Record(dt,self.sid,self.turn or dt.isoformat(),self.model,self.tier,*usage,self.window,last[4]))

    def read(self):
        st=self.path.stat()
        mark=(st.st_ino,st.st_size,st.st_mtime_ns)
        if mark==self.mark:
            return False
        packed=self.path.suffix=='.zst'
        if self.mark and (packed or st.st_ino!=self.mark[0] or st.st_size<=self.mark[1]):
            self.__init__(self.path)
        with self.path.open('rb') as f:
            if packed:
                stream=io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(f))
            else:
                f.seek(self.offset)
                stream=f
            for raw in stream:
                if not packed and not raw.endswith(b'\n'):
                    break
                try:
                    self.line(raw)
                except (ValueError,KeyError,TypeError,AttributeError):
                    self.errors+=1
                self.offset+=len(raw)
        self.mark=mark
        return True

class Index:
    def __init__(self,home=HOME):
        self.home=home
        self.logs={}
        self.records=[]
        self.issues=0

    def scan(self):
        paths={}
        for folder in ('archived_sessions','sessions'):
            for p in (self.home/folder).rglob('rollout-*.jsonl*'):
                if p.name.endswith(('.jsonl','.jsonl.zst')):
                    k=p.name.split('.jsonl')[0][-36:]
                    if k not in paths or p.suffix=='.jsonl':
                        paths[k]=p
        changed=bool(self.logs.keys()-set(paths.values()))
        self.logs={p:self.logs.get(p) or Log(p) for p in paths.values()}
        self.issues=0
        for log in self.logs.values():
            try:
                changed=log.read() or changed
                self.issues+=log.errors
            except (OSError,zstandard.ZstdError):
                self.issues+=1
        if changed:
            self.records=sorted((r for l in self.logs.values() for r in l.items),key=lambda r:r.time)
        return changed

