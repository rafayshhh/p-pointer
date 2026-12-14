"""Opt-in bounded realtime adapters. Audio callbacks never directly authorize desktop actions."""
import asyncio
import base64
import json
from .credentials import load_key


async def _bounded(sender, receiver, stop, timeout):
    tasks = [asyncio.create_task(sender()), asyncio.create_task(receiver())]
    stopper = asyncio.create_task(stop.wait())
    try:
        async with asyncio.timeout(timeout):
            done, _ = await asyncio.wait([*tasks, stopper], return_when=asyncio.FIRST_COMPLETED)
            if tasks[0] in done:
                await tasks[0]  # Surface capture/send failures immediately.
                done, _ = await asyncio.wait([tasks[1], stopper], return_when=asyncio.FIRST_COMPLETED)
            if tasks[1] in done: await tasks[1]
    finally:
        for task in [*tasks, stopper]: task.cancel()
        await asyncio.gather(*tasks, stopper, return_exceptions=True)


class OpenAIRealtimeTranscriber:
    def __init__(self, model="gpt-live-transcribe", connector=None):
        self.model, self.connector = model, connector

    async def run(self, chunks, on_text, stop=None, max_seconds=60):
        if not 1 <= max_seconds <= 300: raise ValueError("Realtime duration must be bounded")
        from websockets.asyncio.client import connect
        connector = self.connector or connect
        stop = stop or asyncio.Event()
        key = load_key("openai")
        if not key: raise ValueError("OpenAI key required")
        async with connector("wss://api.openai.com/v1/realtime?intent=transcription",
                             additional_headers={"Authorization": "Bearer " + key}, open_timeout=15,
                             max_size=4 * 1024 * 1024) as connection:
            await connection.send(json.dumps({"type": "session.update", "session": {"type": "transcription",
                "audio": {"input": {"format": {"type": "audio/pcm", "rate": 24000},
                "transcription": {"model": self.model}, "turn_detection": None}}}}))
            async def send():
                async for chunk in chunks:
                    if stop.is_set(): break
                    await connection.send(json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(chunk).decode("ascii")}))
                if not stop.is_set(): await connection.send(json.dumps({"type": "input_audio_buffer.commit"}))
            async def receive():
                async for message in connection:
                    event = json.loads(message)
                    kind = event.get("type", "")
                    if kind == "conversation.item.input_audio_transcription.delta": on_text(event.get("delta", ""), False)
                    elif kind == "conversation.item.input_audio_transcription.completed":
                        on_text(event.get("transcript", ""), True)
                        return
                    elif kind == "error" or kind.endswith("transcription.failed"):
                        raise RuntimeError("Realtime transcription failed")
                raise RuntimeError("Realtime stream ended without a completed transcript")
            await _bounded(send, receive, stop, max_seconds)


class GeminiLiveVoice:
    def __init__(self, model, client=None):
        if not model: raise ValueError("Gemini Live model must be configured")
        self.model, self.client = model, client

    async def run(self, chunks, on_text, on_audio, stop=None, max_seconds=60):
        if not 1 <= max_seconds <= 300: raise ValueError("Realtime duration must be bounded")
        from google import genai
        if self.client is None:
            key = load_key("gemini")
            if not key: raise ValueError("Gemini key required")
            self.client = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
        stop = stop or asyncio.Event()
        config = {"response_modalities": ["AUDIO"], "input_audio_transcription": {}, "output_audio_transcription": {},
                  "system_instruction": "Transcribe or discuss the user's task. Never claim to execute desktop actions. Desktop actions require the separate guarded task engine."}
        async with self.client.aio.live.connect(model=self.model, config=config) as session:
            async def send():
                async for chunk in chunks:
                    if stop.is_set(): break
                    await session.send_realtime_input(audio={"data": chunk, "mime_type": "audio/pcm;rate=16000"})
                if not stop.is_set(): await session.send_realtime_input(audio_stream_end=True)
            async def receive():
                async for message in session.receive():
                    content = getattr(message, "server_content", None)
                    if content:
                        for key in ("input_transcription", "output_transcription"):
                            transcription = getattr(content, key, None)
                            if transcription and transcription.text: on_text(transcription.text, key == "input_transcription")
                        if getattr(content, "interrupted", False): on_audio(b"", True)
                    if getattr(message, "data", None): on_audio(message.data, False)
            await _bounded(send, receive, stop, max_seconds)
