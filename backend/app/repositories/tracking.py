import json, sqlite3, time, uuid
from fastapi import HTTPException
from ..services.pricing import Rules, Watch, observed_prices

def uid():
    return uuid.uuid4().hex

def dump(o):
    return json.dumps(o,ensure_ascii=False)

def now():
    return int(time.time())

class PriceStore:
    """Short transactions on the local app event loop, never held across await."""
    def __init__(self,path):
        self.db=sqlite3.connect(path,timeout=3)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS watch_config(id INTEGER PRIMARY KEY, rules TEXT);
        CREATE TABLE IF NOT EXISTS watches(id TEXT PRIMARY KEY, spec TEXT, version INTEGER, revision INTEGER, state TEXT, due INTEGER);
        CREATE TABLE IF NOT EXISTS watch_versions(wid TEXT, v INTEGER, spec TEXT, effective INTEGER, PRIMARY KEY(wid,v));
        CREATE TABLE IF NOT EXISTS watch_runs(id TEXT PRIMARY KEY,wid TEXT,v INTEGER,slot TEXT,ts INTEGER,status TEXT,report TEXT,UNIQUE(wid,slot));
        CREATE INDEX IF NOT EXISTS runs_history ON watch_runs(wid,v,ts);
        CREATE TABLE IF NOT EXISTS pending_actions(id TEXT PRIMARY KEY, expires INTEGER,revision INTEGER,body TEXT,result TEXT);
        CREATE TABLE IF NOT EXISTS favorites(sku TEXT PRIMARY KEY, name TEXT, folder TEXT);
        CREATE TABLE IF NOT EXISTS quotes(id TEXT PRIMARY KEY, run TEXT, sku TEXT, ts INTEGER, data TEXT);
        CREATE INDEX IF NOT EXISTS quote_run ON quotes(run);
        CREATE INDEX IF NOT EXISTS quote_index ON quotes(sku,ts);
        CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY, wid TEXT, run TEXT UNIQUE,ts INTEGER, message TEXT,seen INTEGER);
        INSERT OR IGNORE INTO schema_migrations(version) VALUES(2);
        """)
        with self.db:
            self.db.execute("update watch_runs set status='queued' where status='running'")
            self.db.execute("delete from pending_actions where expires<?",(now(),))

    def rows(self,sql,*args):
        return [dict(r) for r in self.db.execute(sql,args)]

    def rules(self):
        r=self.db.execute("select rules from watch_config").fetchone()
        return Rules.model_validate_json(r[0]) if r else Rules()

    def list(self,archived=False):
        rows=self.rows("select * from watches order by rowid desc")
        return [dict(r,spec=json.loads(r["spec"])) for r in rows if archived or r["state"]!="deleted"]

    def preview(self,a):
        prev=next((r for r in self.list() if r["id"]==a.id),None)
        if a.op in ("list","clarify") or (a.op in ("create","update") and not a.watch):
            raise HTTPException(422,"请补充任务配置")
        if a.op!="create" and not prev:
            raise HTTPException(404,"找不到对应任务")
        if a.op=="create":
            a.id=uid()
            prev=None
        key=uid()
        body=dict(**a.model_dump(),before=prev)
        with self.db:
            self.db.execute("insert into pending_actions values(?,?,?,?,NULL)",
                            (key,now()+900,prev["revision"] if prev else 0,dump(body)))
        return dict(action_id=key,**body)

    def save(self,wid,spec,prev,rules):
        v=prev["version"] if prev else 0
        old=prev["spec"] if prev else {}
        fields=("query","sku","hard")
        effective=spec.get("track") or rules.track.model_dump()
        if prev:
            last=json.loads(self.db.execute("select spec from watch_versions where wid=? and v=?",(wid,v)).fetchone()[0])
        if not prev or spec.get("platform","jd")!=old.get("platform","jd") or any(spec[k]!=old[k] for k in fields) or last["track"]!=effective:
            v+=1
            self.db.execute("insert into watch_versions values(?,?,?,?)",(wid,v,dump(dict(spec,track=effective)),now()))
        due=prev['due'] if prev and spec['hours']==old['hours'] else now()
        state=prev['state'] if prev else 'active'
        self.db.execute("insert or replace into watches values(?,?,?,?,?,?)",
                        (wid,dump(spec),v,prev["revision"]+1 if prev else 1,state,due))

    def settings(self,rules):
        with self.db:
            if rules.track!=self.rules().track:
                for w in self.list():
                    if not w["spec"]["track"]:
                        self.save(w["id"],w["spec"],w,rules)
            self.db.execute("insert or replace into watch_config values(1,?)",(rules.model_dump_json(),))

    def decide(self,key,cancel=False):
        with self.db:
            row=self.db.execute("select * from pending_actions where id=?",(key,)).fetchone()
            if not row or row["expires"]<now():
                raise HTTPException(410,"确认卡片已过期")
            if row["result"]:
                return json.loads(row["result"])
            body=json.loads(row["body"])
            wid,op=body["id"],body["op"]
            prev=next((r for r in self.list() if r["id"]==wid),None)
            if not cancel:
                if (prev["revision"] if prev else 0)!=row["revision"]:
                    raise HTTPException(409,"任务已变化，请重新确认")
                if op in ("create","update"):
                    self.save(wid,body["watch"],prev,self.rules())
                else:
                    state={"delete":"deleted","pause":"paused","resume":"active"}[op]
                    self.db.execute("update watches set state=?,revision=revision+1 where id=?",(state,wid))
            result=dict(id=wid,status="cancelled" if cancel else "confirmed")
            self.db.execute("update pending_actions set result=? where id=?",(dump(result),key))
            return result

    def enqueue(self,w,manual=False):
        t=now()
        step=w["spec"]["hours"]*3600
        if not manual and w["due"]>t:
            return
        slot=w["due"]+(t-w["due"])//step*step
        with self.db:
            prev=self.db.execute("select id from watch_runs where wid=? and v=? and status in ('queued','running')",
                                 (w['id'],w['version'])).fetchone()
            if not manual:
                self.db.execute("update watches set due=? where id=?",(slot+step,w["id"]))
            if prev:
                return prev[0]
            key=uid()
            self.db.execute("insert or ignore into watch_runs values(?,?,?,?,?,'queued','{}')",
                            (key,w["id"],w["version"],key if manual else str(slot),t))
            return key

    def quote(self,p,run=None):
        self.db.execute("insert into quotes values(?,?,?,?,?)",(uid(),run,p.sku,now(),p.model_dump_json()))

    def save_selected(self,products):
        selected={r['sku'] for r in self.rows("select sku from favorites")}
        selected.update(w['spec']['sku'] for w in self.list() if w['state']=='active')
        with self.db:
            for p in products:
                if p.detail_verified and p.sku in selected:
                    self.quote(p)

    def finish(self,job,w,result):
        key,wid=job['id'],w['id']
        t=now()
        scheduled=job["slot"].isdigit()
        missed=scheduled and job["ts"]-int(job["slot"])>60
        prev=self.rows("select ts from watch_runs where wid=? and v=? and id!=? order by ts desc limit 1",wid,job["v"],key)
        gap=bool(missed or (prev and job["ts"]-prev[0]["ts"]>w["spec"]["hours"]*3600+90))
        report=dict(result.report,message=result.message,gap=gap)
        report["observed"]=observed_prices(p.model_dump() for p in result.products)
        alert=report.get("best",{}).get("alert")
        spec=w["spec"]
        message=None
        prior=self.rows("select report from watch_runs where wid=? and v=? and status='ok' order by rowid desc limit 1",wid,job['v'])
        old=json.loads(prior[0]['report']).get('best',{}).get('alert') if prior else None
        current=next((x for x in self.list() if x['id']==wid),None)
        active=current and current['state']=='active' and current['revision']==w['revision']
        with self.db:
            if active and result.status not in ("ok","empty"):
                message=spec["name"]+" · "+result.message
                if result.status in ("login_required","verification_required","access_blocked"):
                    self.db.execute("update watches set state='blocked',revision=revision+1 where id=?",(wid,))
            elif active and alert and spec['target'] and (alert['total']<spec['target'] or
                    spec['inclusive'] and alert['total']==spec['target']):
                if not old or any(old.get(k)!=alert.get(k) for k in ("sku","total","condition")):
                    message=f"{spec['name']} · ¥{alert['total']/100:.2f} · {alert['shop']} {alert['condition']}"
            for p in result.products:
                if p.detail_verified or p.prices:
                    self.quote(p,key)
            self.db.execute("update watch_runs set status=?,ts=?,report=? where id=?",(result.status,t,dump(report),key))
            if message:
                self.db.execute("insert or ignore into notifications values(?,?,?,?,?,0)",(uid(),wid,key,t,message))
        return message

