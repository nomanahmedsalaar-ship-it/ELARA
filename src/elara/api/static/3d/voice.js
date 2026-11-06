/* ELARA Visuals - voice pipeline hooks (Phase 3), browser side.

Uses the free, built-in Web Speech API (speechSynthesis / speechRecognition)
for actual audio. The Python side owns the STT/TTS pipeline HARNESS (see
elara/visuals/voice.py): it exposes speak/listen/language/interrupt routes
that plug in paid or local providers later. By default the back end is a
null sink (free-first, no paid services) and audio plays locally in the
browser, so nothing voice-related leaves the machine unless the owner
configures a provider.

Interruptibility: an in-flight utterance is cancelled on the next speak()
or on an explicit interrupt (barge-in), exactly like the Python controller.
*/

(function () {
  'use strict';

  const VOICES = [];
  const SPEECH_SUPPORT = 'speechSynthesis' in window;

  const STATE = {
    lang: 'en-US',
    listening: false,
    recognizing: false,
    recognized: '',
    interrupted: false,
    talkButton: null,
    langSelect: null,
    switchBtn: null,
    interruptBtn: null,
    statusText: null,
    select: null,
    recognizedVoice: null,
  };

  // ---------------------------------------------------------------------------
  // Internal helpers
  // ---------------------------------------------------------------------------

  function normalizeLanguage(lang) {
    const v = (lang || 'auto').toLowerCase();
    if (v === 'ur' || v === 'urdu' || v === 'roman urdu') return 'ur';
    if (v === 'en' || v === 'english') return 'en';
    return 'auto';
  }

  // Roman-Urdu recognition heuristic: simple word-count scoring, mirrors the
  // server-side detector (elara/visuals/voice.py detect_language).
  function detectRomanUrdu(text) {
    if (!text) return false;
    const markers = [
      'kya', 'karo', 'batao', 'bata', 'hai', 'hain', 'ho', 'hoon', 'tum', 'tu',
      'main', 'mujhe', 'mera', 'meri', 'ye', 'woh', 'kaise', 'kab', 'kitni',
      'accha', 'acha', 'bohat', 'thaa', 'nahi', 'na', 'ya', 'par', 'lekin',
      'toh', 'shukriya', 'kripya', 'dono', 'kyun', 'kaun', 'kahan',
    ];
    const words = text.toLowerCase().split(/\s+/);
    let hits = 0;
    for (const w of words) {
      if (markers.includes(w.trim())) hits += 1;
    }
    return words.length > 0 && hits / words.length >= 0.12;
  }

  // Pick a browser language tag per our policy.
  function langTag(lang) {
    if (lang === 'ur') return 'ur-PK';
    if (lang === 'en') return 'en-US';
    // Adaptive: server requested auto.
    return detectRomanUrdu(STATE.recognized) ? 'ur-PK' : 'en-US';
  }

  // ---------------------------------------------------------------------------
  // Public API (matches the Python VoiceController surface)
  // ---------------------------------------------------------------------------

  async function init(container) {
    const root = container || document;
    STATE.talkButton = root.querySelector('#talkBtn');
    STATE.langSelect = root.querySelector('#voiceLangSelect');
    STATE.switchBtn = root.querySelector('#voiceSwitchBtn');
    STATE.interruptBtn = root.querySelector('#voiceInterruptBtn');
    STATE.statusText = root.querySelector('#hologramText');
    STATE.select = root.querySelector('#selectedVoice');

    if (!SPEECH_SUPPORT) {
      STATE.statusText.textContent = 'SpeechSynthesis unavailable in this browser';
      return;
    }

    // Capabilities query (free voices, no network licensing)
    try {
      const avail = window.speechSynthesis.getVoices();
      VOICES = avail.length ? avail : [];
      STATE.recognizedVoice = null;
      for (const v of VOICES) {
        if (v.lang && v.lang.toLowerCase().startsWith('en') && v.localService) {
          STATE.recognizedVoice = v;
          break;
        }
      }
    } catch (e) {
      // no-op
    }

    wireButtons();
    updateStatus();

    STATE.talkButton.addEventListener('click', onTalkClick);
    STATE.switchBtn.addEventListener('click', onSwitchClick);
    STATE.interruptBtn.addEventListener('click', onInterruptClick);
    STATE.langSelect.addEventListener('change', onLangChange);

    // Keep the Select populated as voices load.
    if (window.speechSynthesis.onvoiceschanged !== null) {
      window.speechSynthesis.onvoiceschanged = () => {
        const avail = window.speechSynthesis.getVoices();
        if (avail.length && !STATE.recognizedVoice) {
          for (const v of avail) {
            if (v.lang && v.lang.toLowerCase().startsWith('en') && v.localService) {
              STATE.recognizedVoice = v;
              break;
            }
          }
        }
        updateStatus();
      };
    }
  }

  function wireButtons() {
    // Disable until we know we can speak.
    STATE.talkButton.disabled = !SPEECH_SUPPORT;
    STATE.interruptBtn.disabled = true;
  }

  function updateStatus() {
    const lang = STATE.langSelect ? STATE.langSelect.value : 'auto';
    STATE.statusText.textContent =
      'Language: ' + (lang === 'auto' ? 'adaptive (en/ur)' : lang);
  }

  // ---------------------------------------------------------------------------
  // Narration (TTS) - interruptible
  // ---------------------------------------------------------------------------

  function onTalkClick() {
    if (STATE.listening) {
      stopListening();
      return;
    }
    if (!SPEECH_SUPPORT) return;
    STATE.interrupted = false;
    STATE.talkButton.classList.add('active');
    STATE.talkButton.textContent = '◷';
    STATE.talkButton.disabled = true;
    STATE.interruptBtn.disabled = false;
    // One press = activate listening; transcription comes via the WS pipeline.
    toggleListening();
  }

  let listeningTimer = null;

  function toggleListening() {
    if (STATE.listening) {
      clearTimeout(listeningTimer);
      STATE.listening = false;
      STATE.talkButton.textContent = '🎤';
      return;
    }
    STATE.listening = true;
    STATE.talkButton.textContent = '🎙 Listening';
    // Auto-stop after 8s to keep UI snappy (server-side STT decides when).
    listeningTimer = setTimeout(() => {
      stopListening();
    }, 8000);
  }

  function stopListening() {
    STATE.listening = false;
    clearTimeout(listeningTimer);
    STATE.talkButton.textContent = '🎤';
    STATE.talkButton.disabled = false;
    STATE.interruptBtn.disabled = true;
  }

  // ---------------------------------------------------------------------------
  // Interruptible sentence playback
  // ---------------------------------------------------------------------------

  function speak(text, language) {
    if (!SPEECH_SUPPORT || !text) return;
    const lang = normalizeLanguage(language);
    const tag = langTag(lang);

    // Barge-in: cancel whatever is playing.
    if (window.speechSynthesis.speaking || window.speechSynthesis.pending) {
      window.speechSynthesis.cancel();
    }

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = tag;
    utterance.rate = 1.0;
    utterance.pitch = 1.0;
    // Pick a voice whose lang matches (free, local).
    if (STATE.recognizedVoice && utterance.lang === STATE.recognizedVoice.lang) {
      utterance.voice = STATE.recognizedVoice;
    }

    utterance.onend = () => {
      STATE.talkButton.textContent = '🎤';
      STATE.talkButton.disabled = false;
      STATE.interruptBtn.disabled = true;
      STATE.listening = false;
      clearTimeout(listeningTimer);
      STATE.recognized = '';
    };
    utterance.onerror = (e) => {
      if (e.error === 'cancel' || e.error === 'interrupted') return; // expected
      STATE.talkButton.textContent = '🎤';
      STATE.talkButton.disabled = false;
      STATE.interruptBtn.disabled = true;
      STATE.listening = false;
      clearTimeout(listeningTimer);
    };

    window.speechSynthesis.speak(utterance);
    // Notify the server that we just spoke (keeps the voice pipeline audit trail).
    postVoiceEvent('voice_speak', { text, language });
  }

  async function interrupt() {
    if (!SPEECH_SUPPORT) return;
    STATE.interrupted = true;
    STATE.talkButton.textContent = '✋';
    window.speechSynthesis.cancel();
    postVoiceEvent('voice_interrupt');
  }

  // ---------------------------------------------------------------------------
  // Server transport (free back-end default: nulls play locally in-browser)
  // ---------------------------------------------------------------------------

  async function postVoiceEvent(type, data) {
    try {
      const res = await fetch('/v1/visuals/live', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ type, ...data }),
      });
      // Fire-and-forget: the visual layer is a hook, not a hard dependency.
    } catch (e) {
      // Offline or server not ready - visual hooks never hard-block the UI.
    }
  }

  // ---------------------------------------------------------------------------
  // Language switching (en <-> ur adaptive)
  // ---------------------------------------------------------------------------

  async function switchLanguage(lang) {
    const norm = normalizeLanguage(lang);
    await postVoiceEvent('voice_switch', { language: norm, mode: 'auto' });
    const label = norm === 'ur' ? 'Roman Urdu' : 'English';
    STATE.langSelect.value = norm;
    STATE.talkButton.title = `Now speaking ${label}`;
  }

  async function onSwitchClick() {
    const current = STATE.langSelect.value;
    const next = current === 'auto' ? (detectRomanUrdu(STATE.recognized) ? 'ur' : 'en') : 'auto';
    await switchLanguage(next);
  }

  async function onLangChange() {
    await switchLanguage(STATE.langSelect.value);
  }

  async function onInterruptClick() {
    await interrupt();
  }

  // ---------------------------------------------------------------------------
  // Exposed for the main app (WS-driven voice events)
  // ---------------------------------------------------------------------------

  window.Elara3D.Voice = {
    init: init,
    speak: speak,
    interrupt: interrupt,
    switchLanguage: switchLanguage,
    get state() {
      return { ...STATE };
    },
  };
})();
