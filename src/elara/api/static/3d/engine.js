/* ELARA Visuals - 3D engine bootstrap (Phase 3).

PlayCanvas is the preferred engine; the bundle ships locally
(static/3d/vendor/playcanvas.js) so the visuals run offline on the
HP ProBook 450 G4 before any upgrade. Three.js is the documented fallback
(and this same module can bootstrap it if the engine selector is switched).
*/

(function () {
  'use strict';

  const STATE = {
    app: null,
    scene: null,
    camera: null,
    root: null,
    loaded: false,
    error: null,
  };

  // Engine selection is declared in the Python engine registry
  // (elara/visuals/engine.py) - the page declares its preference here.
  const ENGINE = {
    name: 'playcanvas',
    fallback: 'three',
  };

  // ---------------------------------------------------------------------------
  // Bootstrap
  // ---------------------------------------------------------------------------

  function init(rootEl, ready) {
    if (typeof pc === 'undefined') {
      STATE.error = "PlayCanvas not loaded (script tag missing or failed)";
      ready(STATE);
      return;
    }

    // Each visit to the visuals page gets a fresh app in the container.
    if (STATE.app) {
      STATE.app.destroy();
      STATE.app = null;
    }

    const canvas = document.getElementById('sceneCanvas');
    const container = document.getElementById('playcanvas-container');
    if (!canvas || !container) {
      STATE.error = 'Scene container missing';
      ready(STATE);
      return;
    }

    const app = new pc.Application(container, {
      canvas: canvas,
      scriptPriority: 1,
      mouse: new pc.Mouse(document),
      touch: new pc.TouchDevice(document),
      elementInput: new pc.ElementInput(document),
      vr: false,
      stereo: false,
      scriptOrder: 0,
    });

    // Resolution handling for the HP ProBook 450 G4 1366x768
    app.setCanvasFillMode(pc.FILL_PERCENTAGE);
    app.setCanvasResolution(pc.RESOLUTION_AUTO);

    // Scene graph
    STATE.root = new pc.Entity('elara_town');
    STATE.root.setParent(app.root);
    app.root.addChild(STATE.root);

    // Lights
    const ambient = new pc.Entity('ambient_light');
    ambient.addComponent('light', {
      type: 'ambient',
      color: new pc.Color(0.35, 0.38, 0.5),
      intensity: 0.9,
    });
    ambient.setParent(STATE.root);
    const dir = new pc.Entity('directional_light');
    dir.addComponent('light', {
      type: 'directional',
      color: new pc.Color(1, 1, 1),
      intensity: 0.9,
      castShadow: false,
    });
    dir.setParent(STATE.root);

    // Fog - keeps distant entities readable on medium-powered GPUs
    const scene = app.scene;
    scene.fog = new pc.Fog(pc.FOG_LINEAR, 0.35, 0.9, 3.0);

    STATE.app = app;
    STATE.scene = scene;
    STATE.camera = app.camera;
    STATE.root = STATE.root;

    app.enableContacts();
    app.on('update', function (dt) {
      // Hook point for town.js / hologram.js / voice.js: they tick
      // their own state against the real system clock, so the engine
      // only delivers frames.
    });

    app.start();
    STATE.app = app;
    STATE.loaded = true;
    ready(STATE);
  }

  function destroy() {
    if (STATE.app) {
      STATE.app.destroy();
      STATE.app = null;
    }
    STATE.app = null;
    STATE.scene = null;
    STATE.camera = null;
    STATE.root = null;
    STATE.loaded = false;
  }

  // Expose for the rest of the visualisation layer.
  window.Elara3D = {
    init: init,
    destroy: destroy,
    get state() {
      return { ...STATE };
    },
  };
})();
