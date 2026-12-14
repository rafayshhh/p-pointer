"""Opt-in, in-memory PCM recording and OpenAI speech. No microphone on import."""
import io
import os
import wave
from threading import Lock
from threading import Event
from array import array
import math


class VoiceActivity:
    """CPU-only PCM16 energy VAD with minimum speech and trailing-silence hysteresis."""
    def __init__(self, rate=16000, threshold=.015, silence_seconds=1.2, speech_seconds=.2):
        self.rate, self.threshold = rate, threshold
        self.silence_limit, self.speech_min = silence_seconds, speech_seconds
        self.silence = self.speech = 0.

    def feed(self, pcm):
        if len(pcm) % 2: raise ValueError("PCM16 data must contain whole samples")
        samples = array("h", pcm)
        if not samples: return False
        rms = math.sqrt(sum((s / 32768) ** 2 for s in samples) / len(samples))
        duration = len(samples) / self.rate
        if rms >= self.threshold:
            self.speech += duration
            self.silence = 0
        else:
            self.silence += duration
        return self.speech >= self.speech_min and self.silence >= self.silence_limit


class Recorder:
    def __init__(self, device=None, rate=16000, max_seconds=30, vad=False, on_chunk=None):
        if not 1 <= max_seconds <= 60:
            raise ValueError("Recording limit must be 1..60 seconds")
        self.device, self.rate, self.max_seconds = device, rate, max_seconds
        self.stream = None
        self.data = bytearray()
        self.lock = Lock()
        self.vad = VoiceActivity(rate) if vad else None
        self.on_chunk = on_chunk

    @staticmethod
    def devices():
        import sounddevice
        return [(i, d["name"]) for i, d in enumerate(sounddevice.query_devices()) if d["max_input_channels"] > 0]

    @property
    def recording(self):
        return self.stream is not None and self.stream.active

    def start(self):
        import sounddevice
        if self.stream is not None:
            raise RuntimeError("Recording already started")
        self.data.clear()
        def callback(data, frames, timing, status):
            with self.lock:
                limit = self.rate * self.max_seconds * 2
                self.data.extend(bytes(data)[:max(0, limit - len(self.data))])
                if self.on_chunk: self.on_chunk(bytes(data))
                if self.vad and self.vad.feed(bytes(data)):
                    raise sounddevice.CallbackStop()
                if len(self.data) >= limit:
                    raise sounddevice.CallbackStop()
        self.stream = sounddevice.RawInputStream(samplerate=self.rate, channels=1,
                                                 dtype="int16", device=self.device, callback=callback)
        try:
            self.stream.start()
        except Exception:
            self.stream.close()
            self.stream = None
            raise

    def stop(self):
        if self.stream is None:
            raise RuntimeError("Microphone was not activated")
        try:
            self.stream.stop()
        finally:
            self.stream.close()
            self.stream = None
        audio = io.BytesIO()
        with wave.open(audio, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self.rate)
            wav.writeframes(bytes(self.data))
        self.data.clear()
        audio.seek(0)
        audio.name = "command.wav"
        return audio


class Speech:
    def __init__(self, client=None):
        self._client = client

    @property
    def client(self):
        if self._client is None:
            from openai import OpenAI
            from .credentials import load_key
            self._client = OpenAI(api_key=load_key("openai"), timeout=30, max_retries=1)
        return self._client

    def transcribe(self, audio, language=None, on_delta=None):
        args = {"model": os.getenv("OPENAI_TRANSCRIBE_MODEL", "gpt-transcribe"), "file": audio}
        if language:
            if args["model"] == "gpt-transcribe":
                args["extra_body"] = {"languages": [language]}
            else:
                args["language"] = language
        if on_delta:
            stream = self.client.audio.transcriptions.create(**args, stream=True)
            final, chunks = None, []
            try:
                for event in stream:
                    if event.type == "transcript.text.delta":
                        chunks.append(event.delta)
                        on_delta(event.delta)
                    elif event.type == "transcript.text.done": final = event.text
            finally:
                if hasattr(stream, "close"): stream.close()
            if final is None: raise RuntimeError("Transcription stream did not complete")
            return final
        return self.client.audio.transcriptions.create(**args).text

    def synthesize(self, text):
        response = self.client.audio.speech.create(model=os.getenv("OPENAI_SPEECH_MODEL", "gpt-4o-mini-tts"),
                                                  voice="coral", input=text, response_format="wav")
        return response.content


def command(text):
    """Only exact control phrases are commands; arbitrary transcripts stay task text."""
    return {"pause": "pause", "resume": "resume", "stop": "stop",
            "take over": "stop", "رکو": "stop", "روک دو": "stop",
            "explain what you are doing": "status", "undo": "undo", "undo the last action": "undo",
            "save the project": "save", "export the result": "export", "start task": "start"}.get(text.strip().casefold(), "task")


class AudioPlayer:
    def __init__(self):
        self.cancelled = Event()
        self.stream = None

    def stop(self):
        self.cancelled.set()
        if self.stream is not None:
            try: self.stream.abort()
            except Exception: pass

    def play(self, wav_bytes):
        import sounddevice
        self.cancelled.clear()
        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            if wav.getsampwidth() != 2: raise ValueError("Expected PCM16 WAV")
            with sounddevice.RawOutputStream(samplerate=wav.getframerate(), channels=wav.getnchannels(), dtype="int16") as stream:
                self.stream = stream
                try:
                    while not self.cancelled.is_set():
                        block = wav.readframes(1024)
                        if not block: break
                        stream.write(block)
                finally:
                    self.stream = None


class WindowsSpeech:
    """Optional installed SAPI voices; no microphone and no external audio upload."""
    def __init__(self): self.cancelled = Event()
    def stop(self): self.cancelled.set()
    def speak(self, text):
        import comtypes
        from comtypes.client import CreateObject
        comtypes.CoInitialize()
        try:
            voice = CreateObject("SAPI.SpVoice")
            voice.Speak(text, 1)
            while not voice.WaitUntilDone(50):
                if self.cancelled.is_set():
                    voice.Speak("", 3)
                    break
        finally:
            comtypes.CoUninitialize()
