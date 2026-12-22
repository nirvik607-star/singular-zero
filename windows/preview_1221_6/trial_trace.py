"""Explicit one-shot diagnostic session. No transcript file or microphone access."""
from collections import deque
import json
import mmap
from pathlib import Path
import re
import struct
import time
from uuid import uuid4

POINTER=Path(__file__).resolve().parent/".runtime"/"trial.id"
CAPACITY=256*1024
SECONDS=300
HEADER=struct.Struct("<IId")
PRIVATE=re.compile(r"\b(?:pass(?:word|phrase|code)|pin|secret|api[ -]?key|access token|credential|"
                   r"security code|social security|credit card|verification code|one.time code|otp|"
                   r"private key|login|log in|sign in|bearer|sk-)\b|@|\d(?:[ .-]*\d){5,}|[A-Za-z0-9_-]{32,}",re.I)


def channel(tag):
    return "Local\\SingularZeroTrial_"+tag


def safe_text(text):
    if len(text)>1024 or not text.isprintable() or PRIVATE.search(text):
        return "[withheld]"
    return text


class Trial:
    def __init__(self,path=POINTER):
        self.path=path
        self.deadline=None
        self.buffer=None
        self.rows=deque(maxlen=256)
        self.seq=0
        self.used=False
        self.masked=set()

    def start(self):
        if self.used:
            return
        self.used=True
        self.started=time.monotonic()
        self.deadline=self.started+SECONDS
        self.tag=uuid4().hex
        self.buffer=mmap.mmap(-1,CAPACITY,tagname=channel(self.tag))
        self.path.parent.mkdir(exist_ok=True)
        self.path.write_text(self.tag,encoding="ascii")
        self.add("bar","session",seconds=SECONDS)

    def expired(self,now):
        return self.buffer is not None and now>=self.deadline

    def heard(self,turn,text):
        if self.buffer is None:
            return
        value=safe_text(text)
        if value!=text:
            self.masked.add(turn)
        self.add(turn,"transcript",final=value)

    def literal(self,turn,text):
        if self.buffer is not None:
            self.add(turn,"payload",literal="[withheld]" if turn in self.masked else safe_text(text))

    def add(self,turn,event,**fields):
        now=time.monotonic()
        if self.buffer is None or self.expired(now):
            return
        self.seq+=1
        self.rows.append(dict(seq=self.seq,ms=round(1000*(now-self.started)),turn=turn,event=event,**fields))
        while True:
            data=json.dumps(list(self.rows),separators=(",",":")).encode("ascii")
            if len(data)+HEADER.size<CAPACITY:
                break
            self.rows.popleft()
        # Readers reject a partial publish or an expired view. Nothing here feeds the executor.
        HEADER.pack_into(self.buffer,0,0,0,0.)
        self.buffer[HEADER.size:HEADER.size+len(data)]=data
        HEADER.pack_into(self.buffer,0,self.seq,len(data),self.deadline)

    def close(self):
        if self.buffer is None:
            return
        self.buffer[:]=bytes(CAPACITY)
        self.buffer.close()
        self.buffer=None
        self.rows.clear()
        self.masked.clear()
        try:
            if self.path.read_text(encoding="ascii")==self.tag:
                self.path.unlink()
        except OSError:
            pass


def read_events(path=POINTER):
    try:
        tag=path.read_text(encoding="ascii")
        if not re.fullmatch("[0-9a-f]{32}",tag):
            return []
        with mmap.mmap(-1,CAPACITY,tagname=channel(tag),access=mmap.ACCESS_READ) as buf:
            before=buf[:HEADER.size]
            seq,length,end=HEADER.unpack(before)
            if not seq or length>CAPACITY-HEADER.size or time.monotonic()>=end:
                return []
            data=buf[HEADER.size:HEADER.size+length]
            if before==buf[:HEADER.size]:
                return json.loads(data)
    except (OSError,ValueError):
        pass
    return []


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--after",type=int,default=0)
    parser.add_argument("--wait",type=int,choices=range(0,301),default=0)
    args=parser.parse_args()
    end=time.monotonic()+args.wait
    while True:
        rows=[row for row in read_events() if row["seq"]>args.after]
        if rows or time.monotonic()>=end:
            print(json.dumps(rows,ensure_ascii=True))
            break
        time.sleep(.2)
