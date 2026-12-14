"""Explicit asset, precision-plan and realtime voice commands; never run desktop actions."""
import argparse
import asyncio
import json


async def voice(provider, model, seconds, device):
    from .voice import Recorder
    from .realtime_voice import OpenAIRealtimeTranscriber, GeminiLiveVoice
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue(maxsize=100)
    overflow = asyncio.Event()
    def offer(data):
        try: queue.put_nowait(data)
        except asyncio.QueueFull: overflow.set()
    recorder = Recorder(device=device, rate=24000 if provider == "openai" else 16000,
                        max_seconds=seconds, on_chunk=lambda data: loop.call_soon_threadsafe(offer, data))
    async def chunks():
        while recorder.recording or not queue.empty():
            if overflow.is_set(): raise RuntimeError("Audio sender fell behind; recording stopped")
            try: yield await asyncio.wait_for(queue.get(), .2)
            except TimeoutError: pass
    # Explicit command invocation is the recording opt-in. No background listener.
    print(f"Microphone ON; sending audio to {provider} for up to {seconds}s. Ctrl+C stops. No desktop control.")
    recorder.start()
    try:
        if provider == "openai":
            await OpenAIRealtimeTranscriber(model or "gpt-live-transcribe").run(chunks(),
                lambda text, final: print(("Transcript: " if final else "") + text, flush=True), max_seconds=seconds + 30)
        else:
            # Text-only presentation avoids playing audio that could feed back into the microphone.
            await GeminiLiveVoice(model).run(chunks(), lambda text, incoming: print(text, flush=True),
                lambda data, interrupted: None, max_seconds=seconds + 30)
    finally:
        recorder.stop().close()
        print("Microphone OFF")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    image = commands.add_parser("generate-image", help="Send a prompt and optional source image to the selected provider")
    image.add_argument("--provider", choices=["openai", "gemini"], required=True)
    image.add_argument("--model", required=True)
    image.add_argument("--prompt", required=True)
    image.add_argument("--edit", help="Optional image to upload for editing")
    plan = commands.add_parser("precision-plan", help="Validate JSON and export a reviewable UXP plan without running it")
    plan.add_argument("source")
    plan.add_argument("destination")
    audio = commands.add_parser("realtime-voice", help="Explicitly activate microphone and stream one bounded voice turn")
    audio.add_argument("--provider", choices=["openai", "gemini"], required=True)
    audio.add_argument("--model", default="")
    audio.add_argument("--seconds", type=int, choices=range(1, 61), default=10, metavar="1..60")
    audio.add_argument("--device", type=int)
    args = parser.parse_args(argv)
    try:
        if args.command == "generate-image":
            from .assets import ImageGenerator
            asset = ImageGenerator(args.provider, args.model).generate(args.prompt, args.edit)
            print(json.dumps(vars(asset), indent=2))
        elif args.command == "precision-plan":
            from pathlib import Path
            from .hybrid import PrecisionPlan
            PrecisionPlan.model_validate_json(Path(args.source).read_text(encoding="utf-8")).export(args.destination)
            print("Validated plan exported. Review and apply explicitly in the Photoshop UXP panel.")
        else:
            from .credentials import load_key
            if not load_key(args.provider): raise ValueError("API key required before microphone activation")
            if args.provider == "gemini" and not args.model: raise ValueError("Gemini Live model required")
            asyncio.run(voice(args.provider, args.model, args.seconds, args.device))
        return 0
    except KeyboardInterrupt:
        print("Stopped")
        return 130
    except Exception:
        print("Operation failed; check configuration, inputs and provider availability.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
