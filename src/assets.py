"""Explicit creative assets with provenance, validated images and no overwrite defaults."""
from dataclasses import dataclass, asdict
from pathlib import Path
import base64
import hashlib
import io
import json
import os
import uuid
from PIL import Image
from .config import atomic_json
from .credentials import load_key


@dataclass
class Asset:
    path: str
    source: str
    license: str
    sha256: str
    width: int
    height: int
    provider: str = ""
    model: str = ""


class AssetLibrary:
    def __init__(self, directory=".app-data/assets"):
        self.directory = Path(directory).resolve()

    def add(self, data, source, license, provider="", model=""):
        if not license.strip(): raise ValueError("Asset usage rights must be recorded")
        if len(data) > 50 * 1024 * 1024: raise ValueError("Asset exceeds 50 MB")
        with Image.open(io.BytesIO(data)) as image:
            if image.width * image.height > 50000000: raise ValueError("Asset dimensions too large")
            image.load()
            clean = image.convert("RGBA")
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / (uuid.uuid4().hex + ".png")
        with path.open("xb") as stream: clean.save(stream, format="PNG")
        asset = Asset(str(path), source, license, hashlib.sha256(path.read_bytes()).hexdigest(), clean.width, clean.height, provider, model)
        atomic_json(path.with_suffix(".json"), asdict(asset))
        return asset

    def import_file(self, path, license):
        path = Path(path).resolve(strict=True)
        if path.stat().st_size > 50 * 1024 * 1024: raise ValueError("Asset exceeds 50 MB")
        return self.add(path.read_bytes(), "user_provided", license)

    def list(self):
        return [Asset(**json.loads(path.read_text(encoding="utf-8"))) for path in sorted(self.directory.glob("*.json"))]

    def placement_instruction(self, asset):
        path = Path(asset.path).resolve(strict=True)
        if not path.is_relative_to(self.directory): raise ValueError("Asset outside approved library")
        return f"Use Photoshop Place Embedded to import this approved asset as a smart object: {path}. " \
               "Keep title/body typography and shapes on separate editable layers. Verify placement visually."


class ImageGenerator:
    def __init__(self, provider, model, client=None, library=None):
        if provider not in {"openai", "gemini"} or not model.strip(): raise ValueError("Image provider and model required")
        self.provider, self.model, self._client = provider, model, client
        self.library = library or AssetLibrary()

    @property
    def client(self):
        if self._client is None:
            key = load_key(self.provider)
            if not key: raise ValueError("Configure the image provider API key")
            if self.provider == "openai":
                from openai import OpenAI
                self._client = OpenAI(api_key=key, timeout=120, max_retries=0)
            else:
                from google import genai
                self._client = genai.Client(api_key=key, http_options={"timeout": 120000})
        return self._client

    def generate(self, prompt, edit_path=None):
        if not prompt.strip(): raise ValueError("Asset prompt required")
        if self.provider == "openai":
            if edit_path:
                with open(edit_path, "rb") as source:
                    raw = self.client.images.edit(model=self.model, prompt=prompt, image=source, n=1)
            else:
                raw = self.client.images.generate(model=self.model, prompt=prompt, n=1)
            if not raw.data or not raw.data[0].b64_json: raise RuntimeError("Provider returned no inline image")
            data = base64.b64decode(raw.data[0].b64_json, validate=True)
        else:
            contents = [prompt]
            if edit_path:
                with Image.open(edit_path) as image: contents.append(image.copy())
            raw = self.client.models.generate_content(model=self.model, contents=contents,
                                                       config={"response_modalities": ["TEXT", "IMAGE"]})
            parts = getattr(raw, "parts", None) or []
            images = [p.inline_data.data for p in parts if getattr(p, "inline_data", None)]
            if not images: raise RuntimeError("Provider returned no inline image")
            data = images[0]
        return self.library.add(data, "generated", "Generated asset; use subject to provider terms and input rights",
                                self.provider, self.model)
