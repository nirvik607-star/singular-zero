"""Standalone sherpa worker. No capture imports or device access in replay."""
from pathlib import Path
import json
import os
import time
import sys
import wave
if sys.flags.no_site:
    # Use the base executable directly so terminating QProcess closes capture.
    import site
    import os
    venv=Path(os.environ.get("ZERO_VOICE_VENV") or os.environ.get("ZERO_VENV") or Path(__file__).resolve().parents[2]/".venv")
    if not venv.is_absolute():
        raise RuntimeError("Use an absolute environment path")
    sys.prefix = sys.exec_prefix = str(venv)
    site.addsitedir(str(venv/"Lib/site-packages"))
    sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np
import sherpa_onnx as so

ROOT = Path(__file__).resolve().parents[2]/".local"
INT = Path(os.environ.get("ZERO_ASR_DIR", ROOT/"int8"))
SILERO = Path(os.environ.get("ZERO_VAD_FILE", ROOT/"silero_vad_v6.2.3.onnx"))


def recognizer():
    model = so.OfflineRecognizer.from_transducer(
        **{part:str(INT/(part+".int8.onnx")) for part in ("encoder","decoder","joiner")},
        tokens=str(INT/"tokens.txt"), sample_rate=16000, feature_dim=128, num_threads=4,
        provider="cpu", model_type="nemo_transducer")

    def decode(samples):
        stream = model.create_stream()
        stream.accept_waveform(16000, np.pad(samples,(0,5120)))
        model.decode_stream(stream)
        return stream.result.text.strip()
    decode(np.zeros(16000,np.float32))
    return decode


def detect():
    cfg = so.VadModelConfig()
    cfg.sample_rate = 16000
    v = cfg.silero_vad
    v.model = str(SILERO)
    v.min_silence_duration = 0.62
    v.min_speech_duration = 0.1
    v.max_speech_duration = 20
    return so.VoiceActivityDetector(cfg,buffer_size_in_seconds=30)


def finals(blocks,decode,emit,timing=False):
    vad = detect()
    from collections import deque
    history = deque(maxlen=32*21)
    offset = 0
    active = False
    truncated = False
    quarantine = 0
    for block in blocks:
        if block is None:
            # A PortAudio overflow used to terminate the entire listener.
            # Like V1, discard the partial utterance and reset the detector.
            emit("gap","")
            vad = detect()
            history.clear()
            offset = 0
            active = truncated = False
            quarantine = 25
            continue
        history.append(block)
        offset += len(block)
        vad.accept_waveform(block)
        if quarantine:
            quarantine = 25 if vad.is_speech_detected() else quarantine-1
            while not vad.empty():
                vad.pop()
            if not quarantine:
                history.clear()
            continue
        if truncated:
            # Never promote a continuation of a forced long split to a command.
            while not vad.empty():
                vad.pop()
            if not vad.is_speech_detected():
                truncated = False
            continue
        if not active and vad.is_speech_detected():
            emit("start","")
            active = True
        while not vad.empty():
            first = vad.front.start
            samples = np.array(vad.front.samples,dtype=np.float32)
            vad.pop()
            if active and len(samples)<19*16000:
                # Extend Silero's own endpoint by up to 256 ms on either side.
                memory = np.concatenate(history)
                i = first-(offset-len(memory))
                if 0<=i and i+len(samples)<=len(memory):
                    samples = memory[max(0,i-4096):i+len(samples)+4096]
                started=time.monotonic()
                result=decode(samples)
                if timing:
                    emit("decode",[round(len(samples)/16),round((time.monotonic()-started)*1000)])
                emit("final",result)
            else:
                emit("discard","")
                truncated = True
            active = False


def mic():
    import os
    import queue
    import threading
    if sys.stdin.buffer.readline()!=b"practice\n":
        return
    def parent():
        sys.stdin.buffer.read(1)
        os._exit(0)
    threading.Thread(target=parent,daemon=True).start()
    import sounddevice as sd
    q = queue.Queue(maxsize=128)
    def emit(kind,value):
        print(json.dumps([kind,value,time.monotonic()]),flush=True)

    def callback(data,frames,stamp,status):
        if status or q.full() or frames!=512:
            while True:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break
            q.put_nowait(None)
        else:
            q.put_nowait((time.monotonic(),data[:,0].copy()))

    def blocks():
        pulse = 0
        gap = False
        while True:
            item = q.get(timeout=3)
            now = time.monotonic()
            if item is None or now-item[0]>.85:
                if not gap:
                    gap = True
                    yield None
                continue
            gap = False
            if now-pulse>=1:
                emit("pulse" if pulse else "ready","")
                pulse = now
            yield item[1]

    phase = "model"
    try:
        decode = recognizer()
        phase = "device"
        with sd.InputStream(samplerate=16000,channels=1,blocksize=512,dtype="float32",callback=callback):
            phase = "decoder"
            finals(blocks(),decode,emit,timing="--timing" in sys.argv)
    except queue.Empty:
        emit("fault","frames")
    except Exception:
        emit("fault",phase)


def replay(feed=False):
    from engine import plan,clean
    from math import ceil
    decode = recognizer()
    silence = []
    finals((np.zeros(512,np.float32) for _ in range(320)),decode,lambda *a:silence.append(a))
    assert not silence
    times, missed = [], []
    expected = {(folder,i):want for folder,i,want in [
        ("window",0,"fullscreen"),("window",1,"maximize"),("window",3,"normal"),
        ("window",4,"normal"),("window",6,"fullscreen"),("window",7,"fullscreen"),
        ("window",8,"focus"),("window",9,"full screen the codex window"),
        ("window",10,""),("navigation",22,"click settings"),("navigation",1,""),
        ("navigation",12,"improve voice navigation"),("navigation",16,"cancel")]}
    for folder,i in [("window",i) for i in range(12)]+[("navigation",i) for i in range(23)]:
        want = expected.get((folder,i),"")
        with wave.open(str(ROOT/(folder+"-samples")/(str(i)+".wav"))) as f:
            assert (f.getnchannels(),f.getframerate(),f.getsampwidth())==(1,16000,2)
            pcm = np.frombuffer(f.readframes(f.getnframes()),np.int16).astype(np.float32)/32768
        pcm = np.pad(pcm,(8192,24000))
        results = []
        def timed(samples):
            start = time.perf_counter()
            text = decode(samples)
            times.append((time.perf_counter()-start)*1000)
            return text
        def route(event,s):
            if event!="final":
                return
            if feed:
                print(json.dumps([folder,i,s]),flush=True)
            intent = plan(s)
            if clean(s)=="cancel":
                results.append("cancel")
            elif intent.app not in ("","Codex"):
                results.append("other")
            else:
                results.append(intent.layout or clean(intent.value) or intent.kind)
        finals((pcm[k:k+512] for k in range(0,len(pcm)-511,512)),timed,route)
        if results!=[want]:
            missed.append((folder,i))
    print("Synthetic regression 35 cases (11 positive, 24 abstentions). Failed IDs",missed,"warm decode n",len(times),
          "p50/p95 ms",[round(sorted(times)[ceil(q*len(times))-1]) for q in (.5,.95)] if times else [],
          file=sys.stderr if feed else sys.stdout)
    return int(bool(missed))


if __name__=="__main__":
    if sys.argv[1:]==["--replay"]:
        sys.exit(replay())
    elif sys.argv[1:]==["--fixture-feed"]:
        sys.exit(replay(True))
    elif sys.argv[1:] in (["--practice-mic"],["--practice-mic","--timing"]):
        mic()
    else:
        sys.exit("Select --replay or --practice-mic")
