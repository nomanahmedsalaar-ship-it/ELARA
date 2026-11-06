/* ELARA Visuals - main application (Phase 3).

Composes the three visual sub-systems over the real EventBus feed:
  1. Engine (engine.js)  - PlayCanvas 3D renderer bootstrap
  2. TownView (town.js)  - agent entities updated from town_snapshot
  3. HologramView (hologram.js) - owner presence arrival choreography
  4. Voice (voice.js)    - interruptible speech I/O (browser Web Speech API)

Network: WS /v1/visuals/live broadcasts {type: town_snapshot|hologram_state|
voice_event}. All rendering is a pure function of that stream; when no event
arrives, the town is idle and the hologram stays absent - never fabricated
activity.
*/

(function () {
  'use strict';

  // --- DOM / service refs ---
  const state = {
    ws: null,
    reconnectDelay: 1000,
    connected: false,
    town: null,
    hologram: null,
    voice: null,
    engineState: null,
  };

  // --- Bootstrap PlayCanvas engine ---
  async function bootEngine() {
    return new Promise((resolve, reject) => {
      const start = () => {
        Elara3D.init(document, (es) => {
          state.engineState = es;
          state.town = Elara3D.TownView;
          state.hologram = Elara3D.HologramView;
          resolve();
        });
      };
      if (typeof Elara3D !== 'undefined' && Elara3D.state.loaded) {
        start();
        return;
      }
      // PlayCanvas is loaded via a script tag in index.html; if it isn't
      // loaded yet, defer once (script load event may fire after init).
      const onLoad = () => {
        document.removeEventListener('DOMContentLoaded', onLoad);
        start();
      };
      document.addEventListener('DOMContentLoaded', onLoad);
      // Fallback: also try loading if the script tag hasn't fired yet.
      const t0 = Date.now();
      const poll = setInterval(() => {
        if (typeof pc !== 'undefined' || Date.now() - t0 > 4000) {
          clearInterval(poll);
          start();
        }
      }, 100);
    });
  }

  // --- WebSocket bridge to the real EventBus ---
  function connectVisuals() {
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
    const url = `${proto}://${window.location.host}/v1/visuals/live`;
    const ws = new WebSocket(url);
    state.ws = ws;
    state.connected = false;

    ws.onopen = () => {
      state.connected = true;
      updateStatus(true);
      // Surface ready so the UI knows the visual layer is mounted.
      postVoiceEvent('voice_event', { type: 'ready', payload: { ready: true } });
    };

    ws.onmessage = (evt) => {
      let msg;
      try {
        msg = JSON.parse(evt.data);
      } catch (e) {
        return;
      }
      if (!msg || typeof msg !== 'object') return;

      if (msg.type === 'town_snapshot' && state.town && state.engineState) {
        state.town.renderTown(msg.data, state.hologram && state.hologram.snapshot ? {} : undefined);
        // Hologram state arrives as its own message; also keep the town
        // current (snapshot only carries town data).
      }
      // Hologram state: {type:'hologram_state', data:{...}}
      if (msg.type === 'hologram_state' && state.hologram) {
        state.hologram.render(msg.data);
      }
      if (msg.type === 'voice_event') {
        if (typeof Elara3D.Voice !== 'undefined') {
          Elara3D.Voice.handleRemote(msg.data);
        }
      }
      // Heartbeat to keep the connection alive during idle.
      if (msg.type === 'ready') {
        state.connected = true;
        updateStatus(true);
      }
    };

    ws.onclose = () => {
      state.connected = false;
      updateStatus(false);
      if (state.talkButton) state.talkButton.disabled = true;
      // Reconnect with backoff (free, offline-first visuals).
      const delay = state.reconnectDelay;
      state.reconnectDelay = Math.min(delay * 2, 15000);
      setTimeout(connectVisuals, delay);
    };

    ws.onerror = () => {
      // Error is handled via onclose (which starts reconnect).
    };

    // First message: tune the town view to the current roster.
    function tuneTown() {
      if (state.town && state.engineState) {
        // Do nothing; sync happens on the server's first broadcast.
      }
    }
  }

  // --- Status / HUD helpers ---
  function updateStatus(online) {
    const dot = document.getElementById('statusDot');
    if (!dot) return;
    dot.className = 'status-dot' + (online ? ' online' : ' alert');
  }

  // --- Voice remote events (from the server voice pipeline) ---
  function postVoiceEvent(type, data) {
    try {
      fetch('/v1/visuals/live', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ type, ...data }),
      }).catch(() => {});
    } catch (e) { /* offline - visual hook never hard-blocks */ }
  }

  // --- Boot sequence ---
  document.addEventListener('DOMContentLoaded', async () => {
    try {
      await bootEngine();
      Elara3D.Voice.init(document);
      connectVisuals();
    } catch (err) {
      console.error('[elara.visuals] boot failed:', err);
      const e = document.getElementById('playcanvas-container');
      if (e) e.textContent = 'Failed to initialise the 3D visual layer.';
    }
  });

  // Graceful teardown on page hide.
  window.addEventListener('beforeunload', () => {
    if (typeof Elara3D !== 'undefined') Elara3D.destroy();
  });
})();
