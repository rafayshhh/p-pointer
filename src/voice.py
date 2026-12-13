"""Opt-in, in-memory PCM recording and OpenAI speech. No microphone on import."""
import io
import os
import wave
from threading import Lock


class Recorder:
    def __init__(self, device=None, rate=16000, max_seconds=30):
        if not 1 <= max_seconds <= 60:
            raise ValueError("Recording limit must be 1..60 seconds")
        self.device, self.rate, self.max_seconds = device, rate, max_seconds
        self.stream = None
        self.data = bytearray()
        self.lock = Lock()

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
            self._client = OpenAI(timeout=30, max_retries=1)
        return self._client

    def transcribe(self, audio, language=None):
        args = {"model": os.getenv("OPENAI_TRANSCRIBE_MODEL", "gpt-transcribe"), "file": audio}
        if language:
            if args["model"] == "gpt-transcribe":
                args["extra_body"] = {"languages": [language]}
            else:
                args["language"] = language
        return self.client.audio.transcriptions.create(**args).text

    def synthesize(self, text):
        response = self.client.audio.speech.create(model=os.getenv("OPENAI_SPEECH_MODEL", "gpt-4o-mini-tts"),
                                                  voice="coral", input=text, response_format="wav")
        return response.content


def command(text):
    """Only exact control phrases are commands; arbitrary transcripts stay task text."""
    return {"pause": "pause", "resume": "resume", "stop": "stop",
            "take over": "stop", "رکو": "stop", "روک دو": "stop",
            "explain what you are doing": "status"}.get(text.strip().casefold(), "task")
