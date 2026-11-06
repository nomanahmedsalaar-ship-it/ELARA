/* ELARA Visuals - Agent Town 3D view (Phase 3).

Pure view over the wire protocol:
  { "type": "town_snapshot", "data": { agents: [...], active_tasks: [...], event_count, updated_at } }

Design invariant: entities and animations are created ONLY from the
snapshot body. No phantom activity is generated while the town is idle -
the agents simply sit there. Every change in the scene traces to a real
EventBus event (task.created, step_started/completed/failed, agent
heartbeat, agent.moved) that the Python side published.
*/

(function () {
  'use strict';

  const KIND_COLORS = {
    scout: '#5cb77a',
    executor: '#6e8ef7',
    sensory: '#d4a843',
    artisan: '#d95757',
    quality: '#b359d1',
    cortex: '#3fb6c8',
    hippocampus: '#7a5af3',
    creator: '#f0a040',
    limb: '#5b9aa3',
    generic: '#8b9ab5',
  };

  // Local entities (kept so we do not re-create on every frame).
  const entities = {}; // id -> {entity, ring, label}
  let app = null;
  let root = null;

  // Position interpolation state (smooth move follows real events).
  const history = {}; // id -> {x, y, t}

  function init(_app, _container) {
    app = _app;
    root = app.root;
  }

  // ---------------------------------------------------------------------------
  // Construction / destruction of entity geometry
  // ---------------------------------------------------------------------------

  function createEntity(agent) {
    const { id, name, kind, x, y, radius } = agent;
    const color = new pc.Color(KIND_COLORS[kind] || KIND_COLORS.generic);
    const size = radius * 0.55;

    // Body
    const body = new pc.Entity(`agent_${id}`);
    body.addComponent('model', {
      type: 'box',
      protoAsset: null,
      isStatic: false,
      material: {
        type: 'fixed',
        color: color.clone(),
        opacity: 0.95,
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
      visible: true,
      width: size * 2,
      height: size * 1.1,
      depth: size * 2,
    });
    body.setLocalPosition(x, 0.25, 0);
    body.setLocalScale(1, 1, 1);

    // Directional ring - highlights, arrival, status flash
    const ring = new pc.Entity(`ring_${id}`);
    ring.addComponent('model', {
      type: 'torus',
      protoAsset: null,
      isStatic: false,
      material: {
        type: 'fixed',
        color: new pc.Color(0.35, 0.5, 1),
        opacity: 0.5,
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
      visible: true,
      radius: size * 1.6,
      height: 0.03,
      tessellation: 24,
    });
    ring.setLocalPosition(x, 0.6, 0);
    ring.setLocalRotation(0, 0, 0);

    // Label (html overlay)
    const label = document.createElement('div');
    label.className = 'agent-label';
    label.textContent = name || 'agent';
    label.style.position = 'absolute';
    label.style.left = (x * 100 + 0.5) + '%';
    label.style.top = (y * 100 + 0.5) + '%';
    label.style.fontSize = '12px';
    label.style.color = '#e6e8ee';
    label.style.fontFamily = 'monospace';
    label.style.fontWeight = '700';
    label.style.background = 'rgba(15,20,32,.62)';
    label.style.padding = '3px 7px';
    label.style.borderRadius = '5px';
    label.style.border = '1px solid rgba(139,155,181,.25)';
    label.style.backdropFilter = 'blur(3px)';
    label.style.pointerEvents = 'none';
    label.dataset.id = id;
    document.getElementById('playcanvas-container').appendChild(label);

    const entity = { entity: body, ring: ring, label, id, name, kind, status: 'idle', dirty: true };
    entities[id] = entity;
    return entity;
  }

  function removeEntity(id) {
    const e = entities[id];
    if (!e) return;
    e.entity.destroy();
    e.ring.destroy();
    if (e.label.parentNode) e.label.parentNode.removeChild(e.label);
    delete entities[id];
    delete history[id];
  }

  // ---------------------------------------------------------------------------
  // Town render
  // ---------------------------------------------------------------------------

  function renderTown(snapshot, hologram) {
    const agentMap = {};
    for (const a of snapshot.agents) agentMap[a.id] = a;

    // 1. Create / destroy agents to match the snapshot (real roster only).
    const known = Object.keys(entities);
    for (const id of known) {
      if (agentMap[id]) {
        // alive
      } else {
        removeEntity(id);
      }
    }
    for (const a of snapshot.agents) {
      if (!entities[a.id]) {
        createEntity(a);
      }
    }

    // 2. Update positions/statuses from REAL events (agent.moved etc.)
    const station = {}; // id -> {entity, ring, label}
    for (const [id, e] of Object.entries(entities)) {
      const a = agentMap[id];
      if (!a) continue;

      // Position interpolation: smooth follow of real moves
      if (a.x !== undefined && a.y !== undefined) {
        if (!history[id]) history[id] = { x: a.x, y: a.y, t: 0 };
        const h = history[id];
        const dx = a.x - h.x;
        const dy = a.y - h.y;
        if (Math.abs(dx) > 0.001 || Math.abs(dy) > 0.001) {
          h.x = h.x + dx * Math.min(1, 0.18);
          h.y = h.y + dy * Math.min(1, 0.18);
        }
        e.entity.setLocalPosition(h.x, 0.25, 0);
        e.ring.setLocalPosition(h.x, 0.6, 0);
        e.label.style.left = (h.x * 100 + 0.5) + '%';
        e.label.style.top = (h.y * 100 + 0.5) + '%';
      }

      // Status + highlight from real events
      const statusOrder = { idle: 0, running: 1, completed: 2, failed: 3, moving: 4 };
      const prevStatus = e.status;
      e.status = a.status || 'idle';
      e.ring.visible = true;

      if (a.highlight && e.status !== 'failed') {
        // Real event pulse: ring flares, entity scales up and back down.
        const t = (app && app._deltaTime) || 1;
        const p = (t % 0.45) / 0.45;
        const c = p < 0.5 ? new pc.Color(1, 0.75, 0.2) : new pc.Color(1, 0.4, 0.4);
        e.ring.getComponent('model').material.color.copy(c);
        e.entity.setLocalScale(1 + p * 0.35, 1 + p * 0.35, 1 + p * 0.35);
      } else if (prevStatus === 'running' && e.status === 'idle') {
        // Settled after a run: neutral ring
        const c = new pc.Color(KIND_COLORS[e.kind] || KIND_COLORS.generic);
        c.multiplyScalar(0.7);
        e.ring.getComponent('model').material.color.copy(c);
        e.entity.setLocalScale(1, 1, 1);
      } else if (e.status === 'failed') {
        // Real failure: steady red ring
        const c = new pc.Color(KIND_COLORS[e.kind] || KIND_COLORS.generic);
        c.multiplyScalar(0.8);
        c.r = Math.max(c.r, 0.9);
        e.ring.getComponent('model').material.color.copy(c);
        e.entity.setLocalScale(1.05, 1.05, 1.05);
      } else if (e.status === 'moving') {
        // Real movement event: ring is in transit, entity keeps interpolated pose.
        const c = new pc.Color(KIND_COLORS[e.kind] || KIND_COLORS.generic);
        c.lerp(new pc.Color(0.9, 0.95, 1.3), 0.4);
        e.ring.getComponent('model').material.color.copy(c);
      } else if (e.status === 'idle') {
        const c = new pc.Color(KIND_COLORS[e.kind] || KIND_COLORS.generic);
        c.multiplyScalar(0.75);
        e.ring.getComponent('model').material.color.copy(c);
        e.entity.setLocalScale(1, 1, 1);
      }

      // Status label text (html overlay)
      const badge =
        '<span class="badge badge-' + e.status + '">' + e.status + '</span>';
      e.label.innerHTML = badge + ' ' + (e.name || 'agent');
      e.label.style.color = badgeColor(e.status);

      station[id] = e;
    }

    // 3. Only entities present in the snapshot are rendered.
    for (const id of Object.keys(entities)) {
      if (!agentMap[id]) {
        removeEntity(id);
      }
    }
  }

  function badgeColor(status) {
    const map = {
      idle: '#8b9ab5',
      running: '#8fb0f0',
      completed: '#8fa886',
      failed: '#e08a8a',
      moving: '#8fb0f0',
    };
    return map[status] || '#8b9ab5';
  }

  // ---------------------------------------------------------------------------
  // Public API
  // ---------------------------------------------------------------------------

  window.Elara3D.TownView = {
    init: init,
    renderTown: renderTown,
    destroy: function () {
      for (const id in entities) {
        removeEntity(id);
      }
      entities.length = 0;
      history.length = 0;
    },
  };
})();
