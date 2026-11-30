#!/usr/bin/env python3
"""Benchmark script to compare small.en vs small models for English and Hindi STT."""

import asyncio
import time
import tempfile
from pathlib import Path

import edge_tts

from elara.voice.stt import FasterWhisperSTT


ENGLISH_TEXT = "The quick brown fox jumps over the lazy dog. This is a test of the speech to text system."
HINDI_TEXT = "नमस्ते, यह एक परीक्षण है। मेरा नाम एलेरा है। मैं आपकी सहायता कर सकता हूँ।"
ROMAN_URDU_TEXT = "Namaste, yeh ek test hai. Mera naam Elara hai. Main aapki madad kar sakta hoon."


async def generate_audio(text: str, voice: str, output_path: Path) -> None:
    """Generate audio using edge-tts."""
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(output_path))


def benchmark_transcribe(model_size: str, audio_path: Path, language: str | None = None) -> dict:
    """Benchmark transcription with given model."""
    stt = FasterWhisperSTT(model_size=model_size, device="cpu", compute_type="float32")
    
    start_time = time.perf_counter()
    transcript = stt.transcribe_file(audio_path, language=language)
    elapsed = time.perf_counter() - start_time
    
    return {
        "model": model_size,
        "language": language or "auto",
        "time_seconds": round(elapsed, 2),
        "transcript": transcript.strip(),
        "chars": len(transcript.strip()),
    }


async def main():
    print("=" * 70)
    print("STT Benchmark: small.en (English-only) vs small (Multilingual)")
    print("=" * 70)
    
    # Create temp directory for audio files
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        
        # Generate test audio files
        print("\n[1/4] Generating English test audio (en-US-AriaNeural)...")
        en_audio = tmpdir_path / "en_test.wav"
        await generate_audio(ENGLISH_TEXT, "en-US-AriaNeural", en_audio)
        print(f"       Saved to {en_audio}")
        
        print("\n[2/4] Generating Hindi test audio (hi-IN-SwaraNeural)...")
        hi_audio = tmpdir_path / "hi_test.wav"
        await generate_audio(HINDI_TEXT, "hi-IN-SwaraNeural", hi_audio)
        print(f"       Saved to {hi_audio}")
        
        print("\n[3/4] Generating Roman Urdu test audio (hi-IN-SwaraNeural)...")
        ur_audio = tmpdir_path / "ur_test.wav"
        await generate_audio(ROMAN_URDU_TEXT, "hi-IN-SwaraNeural", ur_audio)
        print(f"       Saved to {ur_audio}")
        
        print("\n[4/4] Running transcription benchmarks...")
        print("-" * 70)
        
        results = []
        
        # Test 1: English audio with small.en
        print("\n>>> English audio + small.en (English-only)")
        r = benchmark_transcribe("small-en", en_audio, language="en")
        results.append(r)
        print(f"    Time: {r['time_seconds']}s | Transcript: {r['transcript'][:80]}...")
        
        # Test 2: English audio with small (multilingual)
        print("\n>>> English audio + small (Multilingual)")
        r = benchmark_transcribe("small", en_audio, language="en")
        results.append(r)
        print(f"    Time: {r['time_seconds']}s | Transcript: {r['transcript'][:80]}...")
        
        # Test 3: English audio with small (auto language)
        print("\n>>> English audio + small (auto-detect)")
        r = benchmark_transcribe("small", en_audio, language=None)
        results.append(r)
        print(f"    Time: {r['time_seconds']}s | Transcript: {r['transcript'][:80]}...")
        
        # Test 4: Hindi audio with small (multilingual)
        print("\n>>> Hindi audio + small (Multilingual)")
        r = benchmark_transcribe("small", hi_audio, language="hi")
        results.append(r)
        print(f"    Time: {r['time_seconds']}s | Transcript: {r['transcript'][:80]}...")
        
        # Test 5: Hindi audio with small.en (should fail/poor quality)
        print("\n>>> Hindi audio + small.en (English-only) - expected poor results")
        r = benchmark_transcribe("small-en", hi_audio, language="hi")
        results.append(r)
        print(f"    Time: {r['time_seconds']}s | Transcript: {r['transcript'][:80]}...")
        
        # Test 6: Roman Urdu audio with small (multilingual)
        print("\n>>> Roman Urdu audio + small (Multilingual)")
        r = benchmark_transcribe("small", ur_audio, language="hi")
        results.append(r)
        print(f"    Time: {r['time_seconds']}s | Transcript: {r['transcript'][:80]}...")
        
        # Test 7: Roman Urdu audio with small.en
        print("\n>>> Roman Urdu audio + small.en (English-only) - expected poor results")
        r = benchmark_transcribe("small-en", ur_audio, language="hi")
        results.append(r)
        print(f"    Time: {r['time_seconds']}s | Transcript: {r['transcript'][:80]}...")
        
        # Summary
        print("\n" + "=" * 70)
        print("SUMMARY")
        print("=" * 70)
        print(f"{'Model':<12} {'Language':<10} {'Audio':<15} {'Time (s)':<10} {'Quality'}")
        print("-" * 70)
        for r in results:
            model = r['model']
            lang = r['language']
            # Determine audio type from transcript content
            if "quick brown" in r['transcript'].lower() or "lazy dog" in r['transcript'].lower():
                audio_type = "English"
            elif "नमस्ते" in r['transcript'] or "परीक्षण" in r['transcript']:
                audio_type = "Hindi"
            elif "namaste" in r['transcript'].lower() or "test" in r['transcript'].lower():
                audio_type = "Roman Urdu"
            else:
                audio_type = "Unknown"
            
            # Quality assessment
            expected = {
                ("small-en", "en"): ENGLISH_TEXT.lower(),
                ("small", "en"): ENGLISH_TEXT.lower(),
                ("small", None): ENGLISH_TEXT.lower(),
                ("small", "hi"): "नमस्ते" if "Hindi" in audio_type else "namaste",
                ("small-en", "hi"): "",
            }
            key = (model, lang)
            if key in expected and expected[key]:
                if expected[key] in r['transcript'].lower():
                    quality = "✓ Excellent"
                elif any(w in r['transcript'].lower() for w in expected[key].split()):
                    quality = "~ Partial"
                else:
                    quality = "✗ Poor"
            else:
                quality = "N/A (wrong model)"
            
            print(f"{model:<12} {lang:<10} {audio_type:<15} {r['time_seconds']:<10} {quality}")
        
        print("\n" + "=" * 70)
        print("RECOMMENDATION")
        print("=" * 70)
        print("• Use 'small-en' (small.en) for English-only transcription (faster)")
        print("• Use 'small' (multilingual) for Hindi/Urdu/auto-detection")
        print("• The STTTool now auto-selects based on language parameter")


if __name__ == "__main__":
    asyncio.run(main())