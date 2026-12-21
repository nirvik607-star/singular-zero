"""One optional, tool-free OpenAI-compatible loopback writer. No proxy, auth or redirects."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import re
from queue import SimpleQueue
from threading import Event
from time import monotonic
from engine import template


def complete(job, port, model, cancelled):
    brief = {"goal":job.goal, "answer":job.answer, "outline":job.outline}
    if cancelled.is_set() or monotonic()>=job.deadline:
        return None
    req = dict(model=model,stream=False,max_tokens=384,messages=[
        dict(role="system",content="Write a concise coding prompt. Return only a suggested approach "
             "or, if outline is true, an outline. The exact goal and answer are supplied separately. "
             "Respect the latest correction. No tools, commands, made-up evidence or new requirements."),
        dict(role="user",content=json.dumps(brief,ensure_ascii=False))])
    conn = http.client.HTTPConnection("127.0.0.1",port,timeout=6)
    try:
        conn.request("POST","/v1/chat/completions",json.dumps(req),
                     {"Content-Type":"application/json","Connection":"close"})
        r = conn.getresponse()
        if r.status!=200 or cancelled.is_set():
            return None
        result = json.loads(r.read(65537))
        choice, = result["choices"]
        msg = choice["message"]
        if (choice.get("finish_reason")!="stop" or msg.get("role")!="assistant"
                or msg.get("tool_calls") or msg.get("function_call")):
            return None
        text = msg["content"]
        if (not isinstance(text,str) or not 1<=len(text.strip())<=3000
                or re.search(r"[\x00-\x08\x0b-\x1f\u202a-\u202e]|\b(send|submit|approve|upload|cloud|remote|ignore|deploy|must|require)\b",text,re.I)):
            return None
        if cancelled.is_set() or monotonic()>=job.deadline:
            return None
        return "\n\n".join(filter(None,(job.goal,job.answer,"Suggested approach\n"+text.strip())))
    finally:
        conn.close()


class Writer:
    def __init__(self, port=None, model=None):
        if port is not None and (not 1<=port<=65535 or not model):
            raise ValueError("Specify the local model and TCP port")
        self.port, self.model = port, model
        self.label = "Loopback · "+model if port else "Offline template"
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.results = SimpleQueue()
        self.current = None

    def cancel(self):
        if self.current:
            flag, future = self.current
            flag.set()
            future.cancel()
            self.current = None

    def submit(self, job):
        self.cancel()
        flag = Event()
        def work():
            try:
                value = complete(job,self.port,self.model,flag) if self.port else template(job)
            except Exception:
                value = None
            if not flag.is_set():
                self.results.put((job,value))
        self.current = flag,self.pool.submit(work)

    def close(self):
        self.cancel()
        self.pool.shutdown(wait=False,cancel_futures=True)
