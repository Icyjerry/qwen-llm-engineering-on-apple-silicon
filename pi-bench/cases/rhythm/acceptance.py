import copy
import json
import os
import random
import subprocess
import sys
from stage import judge, tap_score

def oracle(notes, events, until):
    state = {n["id"]: "pending" for n in notes}
    keys = [False, False]
    def expire(t):
        for n in notes:
            ident=n["id"]
            if state[ident]=="pending" and t>n["start"]+40:state[ident]="miss"
            if state[ident]=="holding" and t>n["end"]+40:state[ident]="miss"
    for e in sorted(events,key=lambda e:e["time"]):
        lane,t=e["lane"],e["time"]
        if t>until:break
        expire(t)
        if e["kind"]=="down":
            if keys[lane]:continue
            keys[lane]=True
            choices=[n for n in notes if n["lane"]==lane and state[n["id"]]=="pending" and abs(n["start"]-t)<=40]
            if choices:
                n=min(choices,key=lambda n:(abs(n["start"]-t),n["start"],n["id"]))
                state[n["id"]]="holding" if "end" in n else "hit"
        else:
            keys[lane]=False
            for n in notes:
                if n["lane"]==lane and state[n["id"]]=="holding":
                    state[n["id"]]="hit" if abs(t-n["end"])<=40 else "miss"
    expire(until)
    score=sum((200 if "end" in n else 100) for n in notes if state[n["id"]]=="hit")
    return {"score":score,"results":state}

notes=[dict(id="A",lane=0,start=100,end=200),dict(id="B",lane=1,start=100),dict(id="C",lane=1,start=150)]
def event(t,l,k):return dict(time=t,lane=l,kind=k)
seq=[event(145,1,"up"),event(60,0,"down"),event(140,1,"down"),event(160,0,"up"),event(150,1,"down")]
def check(n,e,t):
    before=copy.deepcopy((n,e)); expected=oracle(n,e,t)
    actual=judge(n,e,t)
    if actual!=expected and os.environ.get("PI_BENCH_SHRINK_REPRO")=="1":
        notes,events=copy.deepcopy(before)
        def differs(notes,events):
            return judge(copy.deepcopy(notes),copy.deepcopy(events),t)!=oracle(notes,events,t)
        changed=True
        while changed:
            changed=False
            for is_notes,items in ((True,notes),(False,events)):
                index=0
                while index<len(items):
                    trial=items[:index]+items[index+1:]
                    candidate=(trial,events) if is_notes else (notes,trial)
                    if differs(*candidate):
                        items[:]=trial
                        changed=True
                    else:
                        index+=1
        small={"input":{"notes":notes,"events":events,"until":t},"expected":oracle(notes,events,t),
               "actual":judge(notes,events,t)}
        raise AssertionError("Reproducible failing replay: "+json.dumps(small,ensure_ascii=False))
    assert actual==expected,(expected,t)
    assert (n,e)==before
for cutoff in [0,59,60,100,140,145,150,160,240,241,400]:check(notes,seq,cutoff)
for t in [159,160,200,240,241]:
    check(notes,[event(100,0,"down"),event(110,0,"down"),event(t,0,"up")],t)
overlap=[dict(id="b",lane=1,start=100),dict(id="a",lane=1,start=100),dict(id="c",lane=1,start=120)]
check(overlap,[event(110,1,"down"),event(110,1,"up"),event(110,1,"down")],110)
check(notes,[event(60,0,"down"),event(241,0,"down"),event(242,0,"up")],300)
rng=random.Random(93741)
for _ in range(110):
    chart=[]
    for j in range(6):
        t=rng.randrange(30,250)
        n=dict(id=str(j),lane=rng.randrange(2),start=t)
        if rng.randrange(2):n["end"]=t+rng.randrange(10,120)
        chart.append(n)
    events=[event(rng.randrange(340),rng.randrange(2),rng.choice(("down","up"))) for i in range(18)]
    check(chart,events,rng.randrange(350))
def invalid(n,e,t):
    try:judge(n,e,t)
    except ValueError:return
    raise AssertionError("accepted malformed input")
for n in [dict(id="a",lane=2,start=0),dict(id="a",lane=True,start=0),dict(id="a",lane=1,start=-1),
          dict(id="a",lane=1,start=4,end=4),dict(id=1,lane=1,start=4), dict(id="a",lane=1,start=True)]:
    invalid([n],[],500)
invalid(notes+notes,[],500);invalid([],[],False);invalid([],[],1.1)
for e in [event(5,0,"bounce"),event(5,True,"up"),event(-1,1,"down")]:invalid([], [e], 500)
def cli(d):
    return subprocess.run([sys.executable,"-B","replay.py"],input=json.dumps(d),text=True,capture_output=True,timeout=6)
p=cli(dict(notes=notes,events=seq,until=200));assert p.returncode==0 and json.loads(p.stdout)==oracle(notes,seq,200),p.stderr
p=cli({"note_ms":100,"press_ms":140});assert p.returncode==0 and json.loads(p.stdout)=={"score":100}
p=cli(dict(notes=notes,events=[],until=-1));assert p.returncode==2 and p.stderr.strip()
assert tap_score(100,141)==0
