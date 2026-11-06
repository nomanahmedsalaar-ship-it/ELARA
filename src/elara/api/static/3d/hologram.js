/* ELARA Visuals - owner hologram arrival (Phase 3).

The holographic commander is a slow, deliberate choreography:
  particles fade in  -> commander rises  -> forms  -> idle float  -> departure

Design invariant (the personality constraint for visuals): the hologram is
exclusive to a REAL owner-presence signal (runtime.started / owner signing
in / deliberate arrive request). It is not a looping animation:
 ABSENT is the default, and it only appears after an arrival has been
 committed. Every frame it renders is a reaction to a real request, not
 fabricated activity.
*/

(function () {
  'use strict';

  const PHASES = {
    FADE_IN_PARTICLES: 'fade_in_particles',
    RAISE: 'raise',
    FORM: 'form',
    IDLE: 'idle',
    DEPART: 'depart',
  };

  // Local entities.
  const entities = {};

  // Overlay elements (html) for glow + legend.
  let glowOverlay = null;
  let particleCanvas = null;

  function init() {
    // Body: torus + glow sphere
    const container = document.getElementById('playcanvas-container');

    // Glow halo (html overlay) - only visible when the hologram is present.
    glowOverlay = document.createElement('div');
    glowOverlay.className = 'hologlow';
    glowOverlay.style.cssText =
      'position:absolute;inset:0;pointer-events:none;background:radial-gradient(circle, rgba(179,89,209,.0) 0%, rgba(179,89,209,0) 70%);transition:opacity .4s;opacity:0;';
    container.appendChild(glowOverlay);

    // Particle canvas (upward laser-like particles)
    particleCanvas = document.createElement('canvas');
    particleCanvas.className = 'holog-particles';
    particleCanvas.style.cssText =
      'position:absolute;inset:0;pointer-events:none;opacity:0;transition:opacity .5s;';
    container.appendChild(particleCanvas);

    // Commander body entity (torus) - rendered by PlayCanvas
    const body = new pc.Entity('hologram_body');
    body.addComponent('model', {
      type: 'torus',
      protoAsset: null,
      isStatic: false,
      material: {
        type: 'fixed',
        color: new pc.Color(0.7, 0.35, 1),
        opacity: 0,
      },
      serial: '',
      swap: false,
      castShadow: false,
      receiveShadow: false,
      body: null,
      composite: null,
      kinematics: null,
      rig: null,
      animation: null,
      animationTrack: null,
      animFreezeTime: 0,
      animWeight: 1,
      animTile: true,
      animMirror: false,
      physics: null,
      selected: false,
      visible: false,
      radius: 0.6,
      height: 0.04,
      tessellation: 32,
    });
    body.setLocalPosition(0, 1.6, 0);
    body.setLocalRotation(0, 0, 0);
    body.setParent(app.root);

    // Floating ring - arrival marker
    const ring = new pc.Entity('hologram_ring');
    ring.addComponent('model', {
      type: 'torus',
      protoAsset: null,
      isStatic: false,
      material: {
        type: 'fixed',
        color: new pc.Color(0.7, 0.35, 1),
        opacity: 0,
      },
      serial: '',
      swap: false,
      castShadow: false,
      receiveShadow: false,
      body: null,
      composite: null,
      kinematics: null,
      rig: null,
      animation: null,
      animationTrack: null,
      animFreezeTime: 0,
      animWeight: 1,
      animTile: true,
      animMirror: false,
      physics: null,
      selected: false,
      visible: false,
      radius: 1.0,
      height: 0.03,
      tessellation: 32,
    });
    ring.setLocalPosition(0, 1.45, 0);
    ring.setLocalRotation(0, 0, 0);
    ring.setParent(app.root);

    const e = { body, ring, id: 'hologram' };
    entities.e = e;
  }

  // ---------------------------------------------------------------------------
  // Rendering (driven by hologram.js's timeline; only after arrival)
  // ---------------------------------------------------------------------------

  function render(state) {
    // state: { state, phase, progress, ambient }
    if (!entities.e) return;

    const isPresent = state.state === 'present';
    const isTransition =
      state.state === 'arriving' || state.state === 'departing';
    const alpha = isPresent ? (state.ambient || 0) : 0;

    // Body
    const body = entities.e.body;
    body.getComponent('model').material.opacity = alpha;
    body.visible = isPresent || isTransition;

    // Ring
    const ring = entities.e.ring;
    const ringAlpha = isTransition ? (state.progress || 0) : (isPresent ? 0.6 : 0);
    ring.getComponent('model').material.opacity = ringAlpha;
    ring.visible = isTransition || isPresent;

    // Glow overlay
    glowOverlay.style.opacity = alpha;

    // Particles: fade in / out + drift upward while arriving
    const pc = particleCanvas;
    const ctx = pc.getContext('2d');
    const w = pc.width,
      h = pc.height;
    const count = 28;
    const particles = [];
    for (let i = 0; i < count; i++) {
      particles.push({
        x: Math.random() * w,
        y: Math.random() * h,
        r: Math.random() * 1.6 + 0.4,
        dy: -(Math.random() * 20 + 8),
        dx: (Math.random() - 0.5) * 6,
        life: Math.random(),
      });
    }

    if (isPresent) {
      // Idle float: steady glow, particles floating gently upward
      const ambient = state.ambient || 0;
      pc.style.opacity = ambient * 0.55;
      glowOverlay.style.opacity = ambient;

      ctx.clearRect(0, 0, w, h);
      const grad = ctx.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, 120);
      grad.addColorStop(0, `rgba(179,89,209,${ambient * 0.15})`);
      grad.addColorStop(1, 'rgba(179,89,209,0)');
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, w, h);

      for (const p of particles) {
        p.y += p.dy * 0.96 + 0.6;
        p.x += p.dx * 0.5;
        p.life += 0.008;
        if (p.y < -10) {
          p.y = h + 10;
          p.x = Math.random() * w;
          p.life = 0;
        }
        ctx.globalAlpha = ambient * (0.4 + 0.6 * (1 - p.life));
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(179,89,209,${ambient * 0.25 * (1 - p.life)})`;
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    } else if (isTransition) {
      // Arrival: fade body in / rise; particles stream upward.
      const p = state.progress || 0;
      const t = state.state === 'arriving' ? p : 1 - p;
      pc.style.opacity = t * alpha;
      glowOverlay.style.opacity = t * alpha;

      ctx.clearRect(0, 0, w, h);
      const amplitude = 26 + 8 * (1 - t);
      for (const p2 of particles) {
        const y = (p2.y + t * 26 + Math.sin(t * 8 + p2.x) * 6) % (h + 26);
        const life = p2.life + t * 0.6;
        ctx.globalAlpha = t * alpha * 0.5;
        ctx.beginPath();
        ctx.arc(p2.x, y, p2.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(179,89,209,${0.35 * t * alpha})`;
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    } else {
      // Absent: zeroed
      pc.style.opacity = 0;
      glowOverlay.style.opacity = 0;
      // Keep particles quiescent (no phantom stream)
      ctx.clearRect(0, 0, w, h);
    }
  }

  // ---------------------------------------------------------------------------
  // Public API
  // ---------------------------------------------------------------------------

  window.Elara3D.HologramView = {
    init: init,
    render: render,
    destroy: function () {
      for (const id in entities) {
        if (entities[id].entity && entities[id].entity.destroy) {
          entities[id].entity.destroy();
        }
        if (entities[id].label && entities[id].label.parentNode) {
          entities[id].label.parentNode.removeChild(entities[id].label);
        }
      }
      entities = {};
      if (glowOverlay && glowOverlay.parentNode) {
        glowOverlay.parentNode.removeChild(glowOverlay);
      }
      if (particleCanvas && particleCanvas.parentNode) {
        particleCanvas.parentNode.removeChild(particleCanvas);
      }
      glowOverlay = null;
      particleCanvas = null;
    },
  };
})();
