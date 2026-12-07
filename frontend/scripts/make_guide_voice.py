"""Record the voice guide with natural Microsoft neural voices (Egyptian Arabic and English).

Reads the 9 guide lines from src/components/Guide.tsx, asks Azure AI Speech for each one, and saves
public/guide/<lang>/<step>.mp3 plus public/guide/manifest.json. The app then plays these files instead
of the device voice. The whole guide is about 2,700 characters, far inside Azure's free tier.

Usage (from the frontend folder):
    AZURE_SPEECH_KEY=... AZURE_SPEECH_REGION=westeurope python scripts/make_guide_voice.py
Optional: GUIDE_VOICE_AR (default ar-EG-SalmaNeural; ar-EG-ShakirNeural is the male Egyptian voice),
          GUIDE_VOICE_EN (default en-US-AvaMultilingualNeural), GUIDE_RATE (default -4%).
Only the standard library is used, so it runs anywhere Python 3 runs (and in the GitHub "Guide voice" workflow).
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "components" / "Guide.tsx"
OUT = ROOT / "public" / "guide"
Q = r"(\"[^\"]*\"|'[^']*')"
STEP = re.compile(r"text: \{ en: " + Q + r",\s*ar: " + Q + r" \}")


def lines() -> list[dict]:
    found = [{"en": en[1:-1], "ar": ar[1:-1]} for en, ar in STEP.findall(SRC.read_text(encoding="utf-8"))]
    if not found:
        sys.exit("No guide lines found in Guide.tsx")
    return found


def ssml(text: str, lang: str, voice: str, rate: str) -> str:
    # short pauses after sentences make the reading sound less rushed
    body = re.sub(r"([.!?؟،,:])\s+", r'\1<break time="250ms"/> ', escape(text))
    return (f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{lang}">'
            f'<voice name="{voice}"><prosody rate="{rate}">{body}</prosody></voice></speak>')


def synth(text: str, lang: str, voice: str, key: str, region: str, rate: str) -> bytes:
    req = urllib.request.Request(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml(text, lang, voice, rate).encode("utf-8"), method="POST",
        headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml",
                 "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3", "User-Agent": "decisionai-guide"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main() -> None:
    key, region = os.getenv("AZURE_SPEECH_KEY", ""), os.getenv("AZURE_SPEECH_REGION", "")
    if not key or not region:
        sys.exit("Set AZURE_SPEECH_KEY and AZURE_SPEECH_REGION (from the Speech resource in the Azure portal).")
    voices = {"ar": (os.getenv("GUIDE_VOICE_AR", "ar-EG-SalmaNeural"), "ar-EG"),
              "en": (os.getenv("GUIDE_VOICE_EN", "en-US-AvaMultilingualNeural"), "en-US")}
    rate = os.getenv("GUIDE_RATE", "-4%")
    manifest: dict[str, list[int]] = {"ar": [], "en": []}
    for lang, (voice, locale) in voices.items():
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        for n, line in enumerate(lines(), 1):
            try:
                audio = synth(line[lang], locale, voice, key, region, rate)
            except urllib.error.HTTPError as e:
                sys.exit(f"Azure refused step {n} ({lang}, {voice}): {e.code} {e.read()[:200]!r}")
            (OUT / lang / f"{n}.mp3").write_bytes(audio)
            manifest[lang].append(n)
            print(f"{lang} {n}: {len(audio) // 1024} KB")
    manifest["voices"] = {k: v[0] for k, v in voices.items()}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print("Done:", OUT)


if __name__ == "__main__":
    main()
