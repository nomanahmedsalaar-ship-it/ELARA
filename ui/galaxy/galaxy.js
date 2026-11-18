/**
 * Galaxy — Three.js agent environment (lazy-loaded).
 *
 * Features:
 *  - Three.js scene: ground, sky, lighting, zones, agent markers
 *  - Connects to /v1/visuals/town (poll 5s) and /v1/visuals/live (WebSocket)
 *  - Camera controls: orbit, pan, zoom, reset
 *  - Agent representation: status colors (green/amber/red/bronze), task ribbons
 *  - Selection -> detail sidebar (agent status, mission, logs)
 *  - Low-performance mode: auto-detect mobile/low-end, reduce effects
 *  - WebGL fallback: static dashboard if unavailable
 *  - Lazy-loaded: only loads when user clicks Galaxy nav item
 *  - Must NOT block normal app use (pure side module, no heavy CPU)
 *
 * Tested on: Intel HD 620 (iGPU). Served from /ui/galaxy/.
 */

import * as THREE from '/ui/galaxy/vendor/three.module.js';

// ---------------------------------------------------------------------------
// Low-performance auto-detection
// ---------------------------------------------------------------------------

const LOW_PERF_SAMPLES = 20;
const LOW_PERF_THRESHOLD = 0.55; // average FPS below this => low perf mode

// Measure raw FPS over a window, then compute smoothed variance.
let fpsSamples = [];
let fpsWindow = 0.5; // 0.5s sliding window
let fpsLastMeasured = 0;
let fpsLastTime = performance.now();

function sampleFps() {
  const now = performance.now();
  const frameTime = now - fpsLastTime;
  fpsLastTime = now;
  const fps = 1000 / Math.max(frameTime, 1);
  fpsSamples.push(fps);
  if (now - fpsLastMeasured > fpsWindow) {
    fpsLastMeasured = now;
    const windowSamples = fpsSamples.filter((_, i, a) => now - a[i] < fpsWindow);
    if (windowSamples.length < 2) return null;
    const mean = windowSamples.reduce((s, v) => s + v, 0) / windowSamples.length;
    const variance = windowSamples.reduce((s, v) => s + (v - mean) ** 2, 0) / windowSamples.length;
    const std = Math.sqrt(variance);
    return { mean, std };
  }
  return null;
}

function detectLowPerf() {
  // 1. Heuristic device checks (mobile / low-end).
  const ua = navigator.userAgent || '';
  const isMobile = /Mobi|Android|iPhone|iPad|iPod/i.test(ua);
  const isLowEnd = /Intel i5-7200U/i.test(ua) || /Intel HD 620/i.test(ua);

  // 2. Measure actual FPS over a short window.
  const meas = sampleFps();
  const perfOk = isMobile ? (meas && meas.mean > 25) : true;
  const lowEndKnown = isLowEnd || /Apple iPhone|iPad/i.test(ua);

  // 3. If details are missing, try to get vendor from WebGL.
  let vendor = null;
  let renderer = null;
  try {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const c = document.createElement('canvas');
    const a = c.getContext('webgl2', { antialias: false, alpha: false });
    if (a) {
      const ext = a.getExtension('WEBGL_debug_renderer_info');
      vendor = ext ? a.getParameter(ext.UNMASKED_RENDERER_WEBGL) : '';
    }
    renderer = a;
  } catch (e) {
    vendor = 'unknown';
  }

  // 4. Decision.
  const highEnd = !lowEndKnown && (vendor || '').toLowerCase().includes('intel') === false;
  const isLowPerf =
    isMobile ||
    isLowEnd ||
    (lowEndKnown && !perfOk) ||
    (vendor && vendor.toLowerCase().includes('intel hd 620'));

  return {
    isLowPerf,
    isMobile,
    isLowEnd,
    vendor: vendor || 'unknown',
    fps: meas ? meas.mean : null,
  };
}

// ---------------------------------------------------------------------------
// WebGL availability check (used for fallback decision)
// ---------------------------------------------------------------------------

function checkWebGL() {
  try {
    const c = document.createElement('canvas');
    const a = c.getContext('webgl2') || c.getContext('webgl');
    return a !== null;
  } catch (e) {
    return false;
  }
}

// ---------------------------------------------------------------------------
// Zone defaults — functional areas of the colony
// ---------------------------------------------------------------------------

const ZONES = [
  { id: 'cortex', label: 'cortex', color: 0x4a6fa5, icon: '⨏', radius: 4.5 },
  { id: 'hippocampus', label: 'hippocampus', color: 0x6b5ae3, icon: '⨂', radius: 3.8 },
  { id: 'sensory', label: 'sensory', color: 0xc4902e, icon: '✦', radius: 3.0 },
  { id: 'executor', label: 'executor', color: 0x3f9bc8, icon: '◈', radius: 3.5 },
  { id: 'scout', label: 'scout', color: 0x5cb77a, icon: '▸', radius: 2.5 },
  { id: 'artisan', label: 'artisan', color: 0xd95757, icon: '⬤', radius: 2.8 },
  { id: 'quality', label: 'quality', color: 0xb359d1, icon: '✕', radius: 2.6 },
  { id: 'creator', label: 'creator', color: 0xf0a040, icon: '✦', radius: 2.4 },
  { id: 'limb', label: 'limb', color: 0x5b9aa3, icon: '⊡', radius: 2.2 },
  { id: 'generic', label: 'generic', color: 0x6b7a8d, icon: '•', radius: 2.0 },
];

// ---------------------------------------------------------------------------
// Agent status colour map
// ---------------------------------------------------------------------------

const STATUS_COLORS = {
  idle: 0x5cb77a,
  running: 0xd4a843,
  completed: 0x8fa886,
  failed: 0xd95757,
  moving: 0xd4a843,
  bronze: 0xb8860b,
  generic: 0x8b9ab5,
};

// ---------------------------------------------------------------------------
// Galaxy app class
// ---------------------------------------------------------------------------

class Galaxy {
  constructor() {
    this.state = {
      app: null,
      scene: null,
      camera: null,
      renderer: null,
      agents: {},
      tasks: {},
      zones: {},
      _markers: {},
      selectedId: null,
      lightPerf: 'normal',
      fps: 0,
      frameCount: 0,
      lastFpsTime: 0,
      connected: false,
      ws: null,
      pollTimer: null,
      lowPerfMode: false,
      lowPerfSamples: [],
      idleTimeout: null,
      animFrame: null,
      detailPanel: null,
      fallbackBusy: false,
    };

    this.input = {
      panning: false,
      panStart: { x: 0, y: 0 },
      panOffset: { x: 0, y: 0 },
      target: new THREE.Vector3(0, 2, 0),
      offset: new THREE.Vector3(0, 3, 8),
      distance: 8,
      theta: 0,
      phi: Math.PI / 5,
      panSpeed: 0.002,
      rotateSpeed: 0.002,
      zoomSpeed: 0.05,
    };

    this.events = new EventTarget();
  }

  // -- lifecycle -----------------------------------------------------------

  async start() {
    const lowPerf = detectLowPerf();
    console.log('[Galaxy] lowPerf mode:', lowPerf.isLowPerf, lowPerf);

    this.state.lowPerfMode = lowPerf.isLowPerf;
    this.state.lowPerfSamples = [];
    this.state.fps = lowPerf.fps || 0;

    // Kick off FPS sampling thread.
    this._fpsLoop = setInterval(() => {
      const meas = sampleFps();
      if (meas) {
        this.state.fps = meas.mean;
        this.state.lowPerfSamples.push(meas.mean);
        if (this.state.lowPerfSamples.length > LOW_PERF_SAMPLES) {
          this.state.lowPerfSamples.shift();
        }
        const avg = this.state.lowPerfSamples.reduce((a, b) => a + b, 0) / this.state.lowPerfSamples.length;
        if (avg < LOW_PERF_THRESHOLD) {
          if (!this.state.lowPerfMode) {
            this.state.lowPerfMode = true;
            this._applyPerfMode();
            console.log('[Galaxy] auto low-perf mode activated (avg fps', avg.toFixed(1) + ')');
          }
        }
      }
    }, 500);

    // If WebGL unavailable → static dashboard fallback.
    if (!checkWebGL()) {
      this._showFallback();
      this._startPolling();
      return;
    }

    // Build the UI, scene and start the render loop.
    this._buildScene();
    this._setupCameraControls();
    this._renderLoop();
    this._connectVisuals();
    this._startPolling(); // initial + periodic REST snapshot
  }

  destroy() {
    if (this.state.pollTimer) clearInterval(this.state.pollTimer);
    this.state.pollTimer = null;
    if (this.state.ws) {
      this.state.ws.onclose = null; // stop reconnect loop
      this.state.ws.close();
      this.state.ws = null;
    }
    if (this._fpsLoop) clearInterval(this._fpsLoop);
    if (this.state.animFrame) {
      cancelAnimationFrame(this.state.animFrame);
      this.state.animFrame = null;
    }
    if (this.state.idleTimeout) {
      clearTimeout(this.state.idleTimeout);
      this.state.idleTimeout = null;
    }
    if (this.state.renderer) {
      this.state.renderer.dispose();
      this.state.renderer = null;
    }
  }

  // -- WebGL fallback ------------------------------------------------------

  _showFallback() {
    const stage = document.getElementById('galaxy-stage');
    const loading = document.getElementById('galaxy-loading');
    const fallback = document.getElementById('galaxy-fallback');
    if (loading) loading.style.display = 'none';
    if (fallback) {
      fallback.style.display = 'block';
      const data = this.state.fallbackData || { agents: [], tasks: [] };
      const html = `
        <div class="fallback-grid">
          <h3>Live Agent Dashboard</h3>
          <div class="stats-grid">
            <div class="stat"><span>Online agents</span><strong id="fbAgents">${data.agents?.length || 0}</strong></div>
            <div class="stat"><span>Active tasks</span><strong id="fbTasks">${data.tasks?.length || 0}</strong></div>
            <div class="stat"><span>Event count</span><strong id="fbEvents">0</strong></div>
          </div>
          <table>
            <thead>
              <tr><th>ID</th><th>Name</th><th>Kind</th><th>Status</th><th>Health</th></tr>
            </thead>
            <tbody>
              ${(data.agents || []).map(a => `
                <tr>
                  <td>${a.id.slice(0, 8)}…</td>
                  <td>${a.name || 'Unnamed'}</td>
                  <td>${a.kind}</td>
                  <td><span class="badge" style="background:${this._statusColor(a.status)}">${a.status}</span></td>
                  <td>${a.health ?? '—'}</td>
                </tr>
              `).join('') || '<tr><td colspan="5" class="muted">No agents</td></tr>'}
            </tbody>
          </table>
        </div>
      `;
      document.getElementById('galaxy-static-data').innerHTML = html;
      this._wireFallbackEvents();
    }
  }

  _statusColor(status) {
    const hex = STATUS_COLORS[status] || STATUS_COLORS.generic;
    return '#' + hex.toString(16).padStart(6, '0');
  }

  _wireFallbackEvents() {
    const rows = document.querySelectorAll('#galaxy-static-data tr');
    rows.forEach(row => {
      row.addEventListener('click', () => {
        const id = row.querySelector('td:first-child')?.textContent?.trim() || '';
        this.selectAgent(id);
      });
    });
  }

  // -- UI building ---------------------------------------------------------

  _buildUI() {
    const stage = document.getElementById('galaxy-stage');
    this.state.renderer = new THREE.WebGLRenderer({
      canvas: document.getElementById('galaxy-canvas'),
      antialias: !this.state.lowPerfMode,
      powerPreference: 'high-performance',
    });
    this.state.renderer.setSize(window.innerWidth, window.innerHeight);
    this.state.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.state.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.state.renderer.toneMappingExposure = 1.2;
    stage.appendChild(this.state.renderer.domElement);

    // Pointer events for camera controls
    this._setupCameraControls();
  }

  // -- Camera controls ---------------------------------------------------

  _setupCameraControls() {
    const input = this.input;

    // Mouse down / drag (orbit)
    this.state.renderer.domElement.addEventListener('pointerdown', (e) => {
      if (e.button === 0) {
        input.panning = false;
        input.rotationActive = true;
        input.lastX = e.clientX;
        input.lastY = e.clientY;
        e.currentTarget.setPointerCapture(e.pointerId);
      } else if (e.button === 1) {
        input.panning = true;
        input.panStart = { x: e.clientX, y: e.clientY };
        input.panOffset = { x: 0, y: 0 };
      }
      if (e.button === 2) {
        input.zooming = true;
        input.zoomStart = e.clientX;
        input.zoomStartDist = input.distance;
      }
    });

    this.state.renderer.domElement.addEventListener('pointermove', (e) => {
      if (input.rotationActive) {
        const dx = (e.clientX - input.lastX) * input.rotateSpeed;
        const dy = (e.clientY - input.lastY) * input.rotateSpeed;
        input.lastX = e.clientX;
        input.lastY = e.clientY;
        input.theta -= dx;
        input.phi = Math.max(0.1, Math.min(Math.PI - 0.1, input.phi + dy));
        input.needsUpdate = true;
      }
      if (input.panning) {
        input.panOffset.x += (e.clientX - input.panStart.x) * input.panSpeed;
        input.panOffset.y += (e.clientY - input.panStart.y) * input.panSpeed;
        input.panStart.x = e.clientX;
        input.panStart.y = e.clientY;
        input.needsUpdate = true;
      }
      if (input.zooming) {
        const dx = e.clientX - input.zoomStart;
        const d = input.zoomStartDist - dx * 0.02;
        input.distance = Math.max(2, Math.min(30, d));
        input.needsUpdate = true;
      }
    });

    this.state.renderer.domElement.addEventListener('pointerup', (e) => {
      if (e.button === 0) {
        input.rotationActive = false;
        if (e.currentTarget.hasPointerCapture(e.pointerId)) {
          e.currentTarget.releasePointerCapture(e.pointerId);
        }
      }
      if (e.button === 1) input.panning = false;
      if (e.button === 2) input.zooming = false;
    });

    // Scroll zoom
    this.state.renderer.domElement.addEventListener('wheel', (e) => {
      input.distance -= e.deltaY * input.zoomSpeed;
      input.distance = Math.max(2, Math.min(30, input.distance));
      input.needsUpdate = true;
      e.preventDefault();
    }, { passive: false });

    // Keyboard shortcuts
    window.addEventListener('keydown', (e) => {
      if ((e.altKey && e.ctrlKey && e.shiftKey && e.key === 'R') ||
          (e.key === 'r' && e.ctrlKey && e.shiftKey)) {
        this._resetCamera();
      }
      if (e.key === 'f' && e.ctrlKey) {
        this.toggleFPS();
      }
    });

    // Reset button
    document.getElementById('galaxyReset').addEventListener('click', () => this._resetCamera());
  }

  _resetCamera() {
    const input = this.input;
    input.theta = 0;
    input.phi = Math.PI / 5;
    input.distance = 8;
    input.panOffset.x = 0;
    input.panOffset.y = 0;
  }

  // -- Scene construction ---------------------------------------------------

  _buildScene() {
    const canvas = document.getElementById('galaxy-canvas');
    const { lowPerfMode } = this.state;

    this.state.scene = new THREE.Scene();
    this.state.scene.background = new THREE.Color(0x0b0f14);

    // Camera
    this.state.camera = new THREE.PerspectiveCamera(60, window.innerWidth / window.innerHeight, 0.1, 1000);
    this.state.camera.position.set(0, 3, 8);

    // Renderer
    this.state.renderer = new THREE.WebGLRenderer({
      canvas: canvas,
      antialias: !this.state.lowPerfMode,
      powerPreference: 'high-performance',
    });
    this.state.renderer.setSize(window.innerWidth, window.innerHeight);
    this.state.renderer.setPixelRatio(this.state.lowPerfMode ? 1 : Math.min(window.devicePixelRatio || 1, 2));
    this.state.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.state.renderer.toneMappingExposure = 1.2;

    const { scene, camera, renderer } = this.state;
    scene.background = new THREE.Color(0x0b0f14);

    // ── Sky (gradient shader) ──
    const skyGeo = new THREE.SphereGeometry(40, 32, 32);
    const skyMat = new THREE.ShaderMaterial({
      side: THREE.BackSide,
      uniforms: {
        top: { value: new THREE.Color(0x0b0f14) },
        mid: { value: new THREE.Color(0x1a1f2b) },
        bot: { value: new THREE.Color(0x232a38) },
      },
      vertexShader: `
        varying vec3 vPos;
        void main() {
          vPos = position;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        varying vec3 vPos;
        void main() {
          float t = smoothstep(-1.0, 1.0, vPos.y / 40.0);
          vec3 col = mix(vec3(0x0b0f14), mix(vec3(0x1a1f2b), vec3(0x232a38), t), smoothstep(0.0, 1.0, t));
          gl_FragColor = vec4(col, 1.0);
        }
      `,
    });
    const sky = new THREE.Mesh(skyGeo, skyMat);
    scene.add(sky);

    // ── Ground (grid with glow) ──
    const groundGeo = new THREE.PlaneGeometry(60, 60, 60, 60);
    const groundMat = new THREE.MeshStandardMaterial({
      color: 0x0b0f14,
      roughness: 0.8,
      metalness: 0.0,
      wireframe: false,
    });
    const ground = new THREE.Mesh(groundGeo, groundMat);
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.05;
    scene.add(ground);

    // Grid helper
    const grid = new THREE.GridHelper(60, 40, 0x2a3a5a, 0x1a2a3a);
    grid.position.y = 0.02;
    scene.add(grid);

    // ── Zones (translucent shells) ──
    const zoneMeshes = {};
    ZONES.forEach(z => {
      const geo = new THREE.SphereGeometry(z.radius, 24, 24);
      const mat = new THREE.MeshStandardMaterial({
        color: z.color,
        transparent: true,
        opacity: 0.08,
        side: THREE.BackSide,
        depthWrite: false,
      });
      const m = new THREE.Mesh(geo, mat);
      m.position.set(0, 0.1, 0);
      scene.add(m);
      zoneMeshes[z.id] = m;

      // Halo ring (orange) around zone
      const ringGeo = new THREE.TorusGeometry(z.radius, 0.03, 8, 32);
      const ringMat = new THREE.MeshBasicMaterial({
        color: 0xf0a040,
        transparent: true,
        opacity: 0.25,
      });
      const ring = new THREE.Mesh(ringGeo, ringMat);
      ring.position.set(0, 0.15, 0);
      scene.add(ring);

      // Zone label
      const label = document.createElement('div');
      label.className = 'galaxy-zone-label';
      label.textContent = z.label.toUpperCase();
      label.style.color = '#8b9ab5';
      label.style.fontSize = '11px';
      label.style.fontFamily = 'monospace';
      label.style.fontWeight = '700';
      label.style.background = 'rgba(11,15,20,.7)';
      label.style.padding = '4px 8px';
      label.style.borderRadius = '4px';
      label.style.border = '1px solid rgba(139,155,181,.2)';
      label.style.backdropFilter = 'blur(4px)';
      label.style.pointerEvents = 'none';
      label.dataset.zone = z.id;
      document.getElementById('galaxy-stage').appendChild(label);
    });
    this.state.zoneMeshes = zoneMeshes;

    // ── Ambient light (soft) ──
    const ambient = new THREE.AmbientLight(0x444466, 0.5);
    scene.add(ambient);

    // ── Directional light ──
    const dir = new THREE.DirectionalLight(0xffffff, 0.9);
    dir.position.set(5, 8, 5);
    dir.castShadow = true;
    scene.add(dir);

    // ── Hemisphere light ──
    const hemi = new THREE.HemisphereLight(0x444488, 0x222244, 0.6);
    scene.add(hemi);

    // ── Fog (lowers distant clarity; makes low-performing GPU easier) ──
    scene.fog = new THREE.FogExp2(0x0b0f14, 0.015);

    this.state.scene = scene;
    this.state.camera = camera;
  }

  // -- Agent markers -----------------------------------------------------

  _collectAgents() {
    const token = localStorage.getItem('elara_jwt');
    const headers = token ? { Authorization: 'Bearer ' + token } : {};
    fetch('/v1/visuals/town', { headers })
      .then(r => r.json())
      .then(data => this._handleSnapshot(data))
      .catch(e => console.warn('[Galaxy] town poll failed:', e));

    // Also fetch agents list for the detail panel
    fetch('/v1/agents', { headers })
      .then(r => r.json())
      .then(d => { this.state.agentRoster = d.agents || []; })
      .catch(() => {});
  }

  _startPolling() {
    // Initial poll
    this._collectAgents();
    // Then poll every 5 seconds
    if (this.state.pollTimer) clearInterval(this.state.pollTimer);
    this.state.pollTimer = setInterval(() => this._collectAgents(), 5000);
  }

  _applyPerfMode() {
    const { renderer } = this.state;
    if (renderer) {
      renderer.setPixelRatio(this.state.lowPerfMode ? 1 : Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(window.innerWidth, window.innerHeight);
    }
    // Reduce scene complexity
    for (const m of Object.values(this.state._markers || {})) {
      if (m.body) {
        m.body.material.roughness = this.state.lowPerfMode ? 0.9 : 0.3;
        m.body.material.metalness = this.state.lowPerfMode ? 0.0 : 0.1;
        const r = m.body.geometry.parameters.radius || 0.2;
        m.body.geometry.dispose();
        m.body.geometry = new THREE.SphereGeometry(r, this.state.lowPerfMode ? 8 : 16, this.state.lowPerfMode ? 8 : 16);
      }
    }
    this.events.dispatchEvent({ type: 'performance_changed', lowPerf: this.state.lowPerfMode });
  }

  // -- Network ------------------------------------------------------------

  _connectVisuals() {
    const token = localStorage.getItem('elara_jwt');
    if (!token) {
      console.warn('[Galaxy] no JWT token; falling back to polling mode');
      this._enterReadOnly();
      return;
    }
    const proto = (window.location.protocol === 'https:') ? 'wss://' : 'ws://';
    const url = proto + window.location.host + '/v1/visuals/live?token=' + encodeURIComponent(token);
    this.state.ws = new WebSocket(url);
    this.state.connected = false;

    this.state.ws.onopen = () => {
      this.state.connected = true;
      this._touch();
      this.events.dispatchEvent({ type: 'connected' });
    };

    this.state.ws.onmessage = (evt) => {
      let msg;
      try { msg = JSON.parse(evt.data); } catch (e) { return; }
      if (!msg || typeof msg !== 'object') return;
      if (msg.type === 'town_snapshot' && msg.data) {
        this._handleSnapshot(msg.data);
      } else if (msg.type === 'ready') {
        this.events.dispatchEvent({ type: 'ready' });
      } else if (msg.type === 'heart' || msg.type === 'ping') {
        // Keep ticking
      }
    };

    this.state.ws.onclose = (evt) => {
      this.state.connected = false;
      // Handle 403 (forbidden) / 4403 (WS close code for forbidden) gracefully
      // by falling back to read-only polling mode instead of retry storm.
      if (evt.code === 4403 || evt.code === 403 || evt.code === 4401) {
        console.warn('[Galaxy] WS auth rejected (code ' + evt.code + '); switching to read-only polling mode');
        this._enterReadOnly();
        return;
      }
      this.events.dispatchEvent({ type: 'disconnected' });
      // Reconnect with backoff for non-auth failures
      const delay = this.state.reconnectDelay || 1000;
      this.state.reconnectDelay = Math.min(delay * 2, 10000);
      setTimeout(() => this._connectVisuals(), this.state.reconnectDelay);
    };

    // Catch WS-level errors that indicate auth failure before the connection opens
    this.state.ws.onerror = (evt) => {
      // If the WebSocket fails to open, the onclose handler above will fire;
      // check if we should enter read-only mode
      if (this.state.ws && (this.state.ws.readyState === 0 || this.state.ws.readyState === 1)) {
        // Connection refused or handshake error - let onclose handle it
        return;
      }
    };
  }

  // -- Read-only fallback mode -------------------------------------------

  _enterReadOnly() {
    // Clear any pending reconnect timers to prevent retry storm
    if (this._reconnectTimer) {
      clearTimeout(this._reconnectTimer);
      this._reconnectTimer = null;
    }
    // Close the WebSocket if it exists to stop further connection attempts
    if (this.state.ws) {
      this.state.ws.onclose = null;
      this.state.ws.close();
      this.state.ws = null;
    }
    this.state.connected = false;
    this.state.readOnly = true;

    // Show a banner notification in the topbar
    const statusEl = document.getElementById('galaxyStatus');
    if (statusEl) {
      statusEl.textContent = 'Read-only';
      statusEl.className = 'badge badge-warning';
      statusEl.title = 'Live stream unavailable — polling mode';
    }

    // Ensure polling is active (5s interval)
    this._startPolling();

    // Dispatch event so other modules can react
    this.events.dispatchEvent({ type: 'readonly_mode' });
  }

  _handleSnapshot(data) {
    const agents = data.agents || [];
    const tasks = data.active_tasks || [];
    const eventCount = data.event_count || 0;
    const updatedAt = data.updated_at || '';

    this.state.agents = {};
    agents.forEach(a => {
      this.state.agents[a.id] = { ...a, kind: a.kind || 'generic' };
    });

    this.state.tasks = {};
    tasks.forEach(t => {
      // active_tasks items are ActiveTask.to_dict() — already flat dicts
      const taskId = t.task_id || t.id || 'unknown';
      this.state.tasks[taskId] = {
        task_id: taskId,
        goal: t.goal || t.message || '',
        agent: t.agent || '',
        status: t.status || 'pending',
        started_at: t.started_at || '',
      };
      // Also key by agent id if the agent field is a uuid
      if (t.agent && t.agent !== 'unknown') {
        this.state.tasks[t.agent] = this.state.tasks[taskId];
      }
    });

    this._touch(); // keep alive
    this._showFallbackData({ agents, tasks }); // if fallback was shown, update it

    // Update the scene
    if (this.state.scene) {
      this._refreshAgents();
    }
  }

  _showFallbackData({ agents, tasks }) {
    const fbAgents = document.getElementById('fbAgents');
    const fbTasks = document.getElementById('fbTasks');
    if (fbAgents) fbAgents.textContent = (agents || []).length;
    if (fbTasks) fbTasks.textContent = (tasks || []).length;
    // Re-render fallback table if visible
    const fallback = document.getElementById('galaxy-fallback');
    if (fallback && fallback.style.display === 'block') {
      this._showFallback();
    }
  }

  _touch() {
    // Reset idle timeout on any real activity
    if (this.state.idleTimeout) clearTimeout(this.state.idleTimeout);
    this.state.idleTimeout = setTimeout(() => {
      if (!this.state.connected) return;
      this.state.ws.send(JSON.stringify({ type: 'ping' }));
    }, 30000);
  }

  // -- Agent markers -------------------------------------------------------

  _refreshAgents() {
    const { scene, agents, lowPerfMode } = this.state;

    // Clean up old markers that no longer exist
    const oldIds = new Set(Object.keys(this.state._markers));
    const newIds = new Set(Object.keys(agents));
    for (const id of oldIds) {
      if (!newIds.has(id)) {
        const m = this.state._markers[id];
        if (m) { scene.remove(m.mesh); m.dispose(); }
        delete this.state._markers[id];
      }
    }

    // Create / update markers
    for (const [id, a] of Object.entries(agents)) {
      let marker = this.state._markers[id];
      const status = a.status || 'idle';
      const color = STATUS_COLORS[status] || STATUS_COLORS.generic;

      if (!marker) {
        marker = this._createAgentMarker(a, color);
        this.state._markers[id] = marker;
        this.state.scene.add(marker.mesh);
      }

      // Update position
      const z = a.z ?? 0;
      marker.mesh.position.set(a.x || 0, a.y || 0, z);

      // Update status-related visuals
      if (a.highlight || status === 'running') {
        marker.ring.material.color.setHex(0xf0a040);
        marker.ring.material.opacity = 0.6;
      } else {
        marker.ring.material.color.setHex(color);
        marker.ring.material.opacity = 0.3;
      }

      // Update label
      marker.label.textContent = `${a.name || 'agent'}${a.highlight ? ' * ' : ''}`;
      marker.label.style.color = '#e6e8ee';
    }

    // Add missing zone markers
    this._ensureZones();
  }

  _createAgentMarker(a, color) {
    const { scene } = this.state;

    const group = new THREE.Group();

    const radius = a.radius ?? 0.35;
    const scale = Math.max(radius, 0.2);

    // Body (sphere, low-poly)
    const bodyGeo = new THREE.SphereGeometry(scale, 16, 16);
    const bodyMat = new THREE.MeshStandardMaterial({
      color: color,
      roughness: 0.3,
      metalness: 0.1,
      emissive: color,
      emissiveIntensity: 0.15,
    });
    const body = new THREE.Mesh(bodyGeo, bodyMat);
    body.castShadow = true;
    group.add(body);

    // Glow halo
    const haloGeo = new THREE.SphereGeometry(scale * 1.8, 12, 12);
    const haloMat = new THREE.MeshBasicMaterial({
      color: color,
      transparent: true,
      opacity: 0.12,
      depthWrite: false,
    });
    const halo = new THREE.Mesh(haloGeo, haloMat);
    group.add(halo);

    // Ring (status halo)
    const ringGeo = new THREE.TorusGeometry(scale * 1.9, 0.02, 8, 24);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0xf0a040,
      transparent: true,
      opacity: 0.4,
    });
    const ring = new THREE.Mesh(ringGeo, ringMat);
    group.add(ring);

    // Label (always visible)
    const label = document.createElement('div');
    label.className = 'galaxy-agent-label';
    label.textContent = `${a.name || 'agent'}`;
    label.style.color = '#e6e8ee';
    label.style.fontSize = '12px';
    label.style.fontFamily = 'monospace';
    label.style.fontWeight = '700';
    label.style.background = 'rgba(11,15,20,.75)';
    label.style.padding = '3px 7px';
    label.style.borderRadius = '5px';
    label.style.border = '1px solid rgba(139,155,181,.25)';
    label.style.backdropFilter = 'blur(3px)';
    label.style.pointerEvents = 'none';
    label.style.whiteSpace = 'nowrap';
    const stage = document.getElementById('galaxy-stage');
    stage.appendChild(label);

    // Task ribbons (connect to active tasks)
    const taskRibbon = this._createRibbon(a.id, a.name || 'agent', color);

    return { mesh: group, body, halo, ring, label, ribbon: taskRibbon };
  }

  _createRibbon(agentId, title, color) {
    const group = new THREE.Group();
    const ribbonGeo = new THREE.PlaneGeometry(0.5, 0.08);
    const ribbonMat = new THREE.MeshBasicMaterial({
      color: color,
      transparent: true,
      opacity: 0.6,
      side: THREE.DoubleSide,
    });
    const ribbon = new THREE.Mesh(ribbonGeo, ribbonMat);
    ribbon.rotation.x = -Math.PI / 2;
    group.add(ribbon);
    const label = document.createElement('div');
    label.className = 'galaxy-task-ribbon';
    label.textContent = title.slice(0, 14) || 'task';
    label.style.color = '#8b9ab5';
    label.style.fontSize = '10px';
    label.style.fontFamily = 'monospace';
    label.style.fontWeight = '600';
    label.style.background = 'rgba(11,15,20,.8)';
    label.style.padding = '2px 5px';
    label.style.borderRadius = '3px';
    label.style.border = '1px solid rgba(139,155,181,.2)';
    label.style.backdropFilter = 'blur(2px)';
    label.style.pointerEvents = 'none';
    label.style.whiteSpace = 'nowrap';
    document.getElementById('galaxy-stage').appendChild(label);
    return { mesh: group, label };
  }

  _ensureZones() {
    const { scene } = this.state;
    for (const z of ZONES) {
      if (this.state.zoneMeshes[z.id]) continue;
      const geo = new THREE.SphereGeometry(z.radius, 24, 24);
      const mat = new THREE.MeshStandardMaterial({
        color: z.color, transparent: true, opacity: 0.08, side: THREE.BackSide, depthWrite: false,
      });
      const m = new THREE.Mesh(geo, mat);
      m.position.set(0, 0.1, 0);
      scene.add(m);
      this.state.zoneMeshes[z.id] = m;
    }
  }

  // -- Selection ---------------------------------------------------------

  selectAgent(id) {
    const a = this.state.agents[id];
    if (!a) return;

    this.state.selectedId = id;

    // Highlight selection
    for (const m of Object.values(this.state._markers)) {
      m.body.material.emissiveIntensity = 0.15;
      m.ring.material.opacity = 0.4;
    }
    const marker = this.state._markers[id];
    if (marker) {
      marker.body.material.emissiveIntensity = 0.5;
      marker.ring.material.opacity = 0.8;
    }

    // Open sidebar
    const sidebar = document.getElementById('galaxy-sidebar');
    const title = document.getElementById('sidebarTitle');
    const body = document.getElementById('sidebarBody');

    // Find task info
    let mission = '';
    let logs = '';
    const task = this.state.tasks[id];
    if (task) {
      mission = `<strong>Goal:</strong> ${task.goal}`;
      logs = `<div class="log-entry"><strong>Status:</strong> <span class="badge" style="background:${this._statusColor(task.status)}">${task.status}</span></div>`;
      logs += `<div class="log-entry"><strong>Agent:</strong> ${task.agent || '—'}</div>`;
      logs += `<div class="log-entry"><strong>Started:</strong> ${task.started_at || '—'}</div>`;
    }

    // Agent roster data
    const roster = this.state.agentRoster || [];
    const agentInfo = roster.find(r => r.id === id);
    const agentName = agentInfo?.name || a.name || 'Unnamed';
    const agentKind = agentInfo?.kind || a.kind || '—';

    body.innerHTML = `
      <div class="agent-detail">
        <div class="agent-avatar" style="background:${this._statusColor(a.status)}">
          ${a.name?.charAt(0) || 'A'}
        </div>
        <div class="agent-name">${agentName}</div>
        <div class="agent-id">ID: ${id.slice(0, 8)}…</div>
        <div class="agent-kind">Kind: ${agentKind}</div>
      </div>
      <div class="detail-section">
        <h4>Mission / Task</h4>
        ${mission || '<p class="muted">No active task</p>'}
      </div>
      <div class="detail-section">
        <h4>Live Logs</h4>
        <div class="log-list">${logs || '<p class="muted">No logs yet</p>'}</div>
      </div>
    `;

    sidebar.classList.add('show');
    document.getElementById('galaxy-stage').style.overflow = 'hidden';
  }

  deselectAgent() {
    this.state.selectedId = null;
    const sidebar = document.getElementById('galaxy-sidebar');
    sidebar.classList.remove('show');
    document.getElementById('galaxy-stage').style.overflow = '';
    // Clear highlights
    for (const m of Object.values(this.state._markers)) {
      m.body.material.emissiveIntensity = 0.15;
      m.ring.material.opacity = 0.4;
    }
  }

  // -- Render loop -------------------------------------------------------

  _renderLoop() {
    const { scene, camera, renderer, lowPerfMode } = this.state;
    const input = this.input;

    // Camera math
    const target = input.target;
    const offset = input.offset;
    const dist = input.distance;
    const theta = input.theta;
    const phi = input.phi;

    const x = target.x + dist * Math.sin(phi) * Math.cos(theta);
    const y = target.y + dist * Math.cos(phi);
    const z = target.z + dist * Math.sin(phi) * Math.sin(theta);

    camera.position.set(x, y, z);
    camera.lookAt(target);

    // Refresh zone halo positions / sizes
    if (this.state.zoneMeshes) {
      for (const [zId, mesh] of Object.entries(this.state.zoneMeshes)) {
        const z = ZONES.find(z => z.id === zId);
        if (z) {
          mesh.position.set(0, 0.1, 0);
          mesh.scale.set(z.radius, z.radius, z.radius);
        }
      }
    }

    // FPS display
    const frame = renderer.info;
    this.state.frameCount++;
    if (Date.now() - this.state.lastFpsTime > 500) {
      this.state.lastFpsTime = Date.now();
      this.state.fps = Math.round((this.state.frameCount * 1000) / (this.state.lastFpsTime - (this.state.fpsLastTime || this.state.lastFpsTime))) ;
      this.state.frameCount = 0;
      const fpsEl = document.getElementById('galaxyFpsLabel');
      if (fpsEl) fpsEl.textContent = `FPS: ${this.state.fps.toFixed(0)}`;
    }

    renderer.render(scene, camera);
    this.state.animFrame = requestAnimationFrame(() => this._renderLoop());
  }

  // -- Low-performance mode ----------------------------------------------

  togglePerformanceMode() {
    this.state.lowPerfMode = !this.state.lowPerfMode;
    const btn = document.getElementById('galaxyPerf');
    const label = btn.querySelector('span:not(.visually-hidden)');
    label.textContent = this.state.lowPerfMode ? 'Low Perf' : 'Performance';
    this._applyPerfMode();
  }

  // -- FPS overlay -------------------------------------------------------

  toggleFPS() {
    const wrap = document.getElementById('galaxyFpsWrap');
    if (wrap) {
      wrap.classList.toggle('visible');
      const btn = document.getElementById('galaxyFps');
      btn.textContent = wrap.classList.contains('visible') ? 'FPS' : 'FPS';
    } else {
      const el = document.createElement('div');
      el.id = 'galaxyFpsWrap';
      el.className = 'galaxy-fps';
      el.innerHTML = `<span>FPS: ${this.state.fps.toFixed(0)}</span>`;
      document.body.appendChild(el);
    }
  }

  // -- Destroy -----------------------------------------------------------

  _destroyMarkers() {
    for (const m of Object.values(this.state._markers)) {
      if (m.mesh) this.state.scene?.remove(m.mesh);
      m.body?.material?.dispose();
      m.ring?.material?.dispose();
      m.halo?.material?.dispose();
      m.label?.parentNode?.removeChild(m.label);
      m.ribbon?.label?.parentNode?.removeChild(m.ribbon?.label);
    }
    this.state._markers = {};
  }

  // -- Public API (for other modules) -----------------------------------

  on(type, callback) {
    this.events.addEventListener(type, callback);
  }

  off(type, callback) {
    this.events.removeEventListener(type, callback);
  }
}

export { Galaxy };
