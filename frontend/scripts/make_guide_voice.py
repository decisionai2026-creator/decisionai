"""Record the voice guide with natural AI voices (Egyptian Arabic and English): ElevenLabs or Microsoft Azure.

Reads the guide lines from src/components/Guide.tsx, asks the voice service for each one, and saves
public/guide/<lang>/<step id>.mp3 plus public/guide/manifest.json. Steps that already have a recording are kept
(so only new steps use up ElevenLabs characters); set GUIDE_REDO=1 to record every step again. The app then plays these files instead
of the device voice. The whole guide is about 2,700 characters, far inside Azure's free tier.

ElevenLabs (free plan: non-commercial use, with a "Voice: ElevenLabs" credit, which the guide shows):
    GUIDE_PROVIDER=elevenlabs ELEVENLABS_API_KEY=... GUIDE_VOICE_AR=<voice id> GUIDE_VOICE_EN=<voice id> python scripts/make_guide_voice.py
    Voice ids come from the ElevenLabs Voice Library (search "Egyptian"); model eleven_multilingual_v2.

Azure, usage (from the frontend folder):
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
STEP = re.compile(r"\{ id: '([a-z_]+)'.*?text: \{ en: " + Q + r",\s*ar: " + Q + r" \}", re.S)
REDO = os.getenv("GUIDE_REDO", "") == "1"


def lines() -> list[dict]:
    found = [{"id": sid, "en": en[1:-1], "ar": ar[1:-1]} for sid, en, ar in STEP.findall(SRC.read_text(encoding="utf-8"))]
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


# How names should be said (only in the recording; the screen keeps the normal spelling)
SAY_AS = {"en": [(re.compile(r"\bDecisionai\b"), "Decision AI")], "ar": [(re.compile(r"\bDecisionai\b"), "Decision AI")]}


def spoken(text: str, lang: str) -> str:
    for pattern, said in SAY_AS.get(lang, []):
        text = pattern.sub(said, text)
    return text


def eleven(text: str, voice_id: str, key: str) -> bytes:
    body = json.dumps({"text": text, "model_id": os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2"),
                       "voice_settings": {"stability": float(os.getenv("ELEVENLABS_STABILITY", "0.4")), "similarity_boost": 0.8,
                                          "style": float(os.getenv("ELEVENLABS_STYLE", "0.35")), "use_speaker_boost": True}})
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128",
        data=body.encode("utf-8"), method="POST",
        headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def main_elevenlabs() -> None:
    key = os.getenv("ELEVENLABS_API_KEY", "")
    voices = {"ar": os.getenv("GUIDE_VOICE_AR", ""), "en": os.getenv("GUIDE_VOICE_EN", "")}
    if not key:
        sys.exit("Set ELEVENLABS_API_KEY (ElevenLabs > Developers > API keys).")
    old = json.loads((OUT / "manifest.json").read_text(encoding="utf-8")) if (OUT / "manifest.json").exists() else {}
    manifest: dict = {"ar": old.get("ar", []), "en": old.get("en", []), "voices": old.get("voices", {})}
    for lang, voice in voices.items():
        if not voice:
            print(f"No {lang} voice id given: the {lang} recordings stay as they are.")
            continue
        have = set() if REDO else {str(x) for x in manifest[lang]}
        manifest[lang] = []
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        for line in lines():
            n = line["id"]
            if n in have and (OUT / lang / f"{n}.mp3").exists():
                manifest[lang].append(n)
                continue
            try:
                audio = eleven(spoken(line[lang], lang), voice, key)
            except urllib.error.HTTPError as e:
                sys.exit(f"ElevenLabs refused step {n} ({lang}, voice {voice}): {e.code} {e.read()[:300]!r}")
            (OUT / lang / f"{n}.mp3").write_bytes(audio)
            manifest[lang].append(n)
            print(f"{lang} {n}: {len(audio) // 1024} KB")
    manifest["voices"].update({k: v for k, v in voices.items() if v})
    manifest["credit"] = "Voice: ElevenLabs"
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print("Done:", OUT)


def main() -> None:
    if os.getenv("GUIDE_PROVIDER", "azure").lower() == "elevenlabs":
        return main_elevenlabs()
    key, region = os.getenv("AZURE_SPEECH_KEY", ""), os.getenv("AZURE_SPEECH_REGION", "")
    if not key or not region:
        sys.exit("Set AZURE_SPEECH_KEY and AZURE_SPEECH_REGION (from the Speech resource in the Azure portal).")
    voices = {"ar": (os.getenv("GUIDE_VOICE_AR") or "ar-EG-SalmaNeural", "ar-EG"),
              "en": (os.getenv("GUIDE_VOICE_EN") or "en-US-AvaMultilingualNeural", "en-US")}
    rate = os.getenv("GUIDE_RATE", "-4%")
    manifest: dict[str, list[str]] = {"ar": [], "en": []}
    for lang, (voice, locale) in voices.items():
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        for line in lines():
            n = line["id"]
            try:
                audio = synth(spoken(line[lang], lang), locale, voice, key, region, rate)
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
