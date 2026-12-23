// Offline 3D viewer. One WebGL2 context serves every viewer and copies frames to 2D canvases,
// so a deck can hold many models without reaching the browser's context limit.
(() => {
  'use strict';
  const views = [...document.querySelectorAll('.viewer')];
  const screen = document.createElement('canvas');
  const gl = screen.getContext('webgl2', {antialias: true, alpha: false});
  if (!gl) return; // The still images stay in place.

  const VERTEX = `#version 300 es
    layout(location=0) in vec3 position;
    layout(location=1) in vec4 tint;
    uniform mat3 axes; uniform vec3 target; uniform vec2 focal; uniform float distance, size;
    out vec3 eye; out vec3 color;
    void main() {
      eye = axes * (position - target) - vec3(0, 0, distance);
      color = tint.rgb;
      float near = 0.01, far = distance + 10.0;
      gl_Position = vec4(focal * eye.xy, (-(far + near) * eye.z - 2.0 * far * near) / (far - near), -eye.z);
      gl_PointSize = max(size / max(-eye.z, near), 1.0);
    }`;
  const FRAGMENT = `#version 300 es
    precision highp float;
    in vec3 eye; in vec3 color; uniform bool solid; out vec4 result;
    void main() {
      float light = 1.0;
      if (solid) {
        vec3 n = normalize(cross(dFdx(eye), dFdy(eye)));
        if (dot(n, eye) > 0.0) n = -n;
        light = 0.38 + 0.67 * max(dot(n, normalize(vec3(0.35, 0.55, 0.76))), 0.0);
      } else {
        vec2 p = gl_PointCoord - 0.5;
        if (dot(p, p) > 0.25) discard;
      }
      result = vec4(color * light, 1);
    }`;
  let program, uniforms, buffers;

  function setup() {
    program = gl.createProgram();
    for (const [type, code] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, code);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return false;
    gl.useProgram(program);
    gl.enable(gl.DEPTH_TEST);
    uniforms = {};
    for (const name of ['axes', 'target', 'focal', 'distance', 'size', 'solid']) {
      uniforms[name] = gl.getUniformLocation(program, name);
    }
    buffers = new Map();
    return true;
  }
  if (!setup()) return;

  function load(state) {
    if (buffers.has(state.asset)) return buffers.get(state.asset);
    const text = atob(document.getElementById('model-' + state.asset).textContent);
    const bytes = new Uint8Array(text.length);
    for (let i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i);
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, bytes.subarray(0, state.points * 16), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 4, gl.UNSIGNED_BYTE, true, 0, state.points * 12);
    if (state.triangles) {
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, bytes.subarray(state.points * 16), gl.STATIC_DRAW);
    }
    buffers.set(state.asset, vao);
    return vao;
  }

  const radians = Math.PI / 180;
  // Rows are the camera's right, up and backward directions in the z-up model frame.
  function axes(s) {
    const [cy, sy, cp, sp] = [Math.cos(s.yaw), Math.sin(s.yaw), Math.cos(s.pitch), Math.sin(s.pitch)];
    return [[-sy, cy, 0], [-sp * cy, -sp * sy, cp], [cp * cy, cp * sy, sp]];
  }

  function draw(s) {
    const box = s.canvas.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const scale = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.round(box.width * scale), h = Math.round(box.height * scale);
    // Multisampling skips the round edges of points, so clouds are drawn larger and scaled down.
    const fine = s.triangles ? 1 : 2, W = w * fine, H = h * fine;
    // Grow the shared surface only. Each view uses its lower left corner.
    if (screen.width < W) screen.width = W;
    if (screen.height < H) screen.height = H;
    if (s.canvas.width !== w) s.canvas.width = w;
    if (s.canvas.height !== h) s.canvas.height = h;
    gl.bindVertexArray(load(s));
    gl.viewport(0, 0, W, H);
    gl.clearColor(...s.paper, 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const t = Math.tan(s.fov / 2);
    // Keep the original width in frame when full screen makes the view narrower.
    const fit = Math.min(1, w / h / s.aspect);
    gl.uniformMatrix3fv(uniforms.axes, true, axes(s).flat());
    gl.uniform3fv(uniforms.target, s.target);
    gl.uniform2f(uniforms.focal, fit * h / w / t, fit / t);
    gl.uniform1f(uniforms.distance, s.distance);
    gl.uniform1f(uniforms.size, s.point * H * s.home.distance);
    gl.uniform1i(uniforms.solid, s.triangles ? 1 : 0);
    if (s.triangles) gl.drawElements(gl.TRIANGLES, s.triangles * 3, gl.UNSIGNED_INT, 0);
    else gl.drawArrays(gl.POINTS, 0, s.points);
    s.canvas.getContext('2d').drawImage(screen, 0, screen.height - H, W, H, 0, 0, w, h);
  }

  let queued = false, last = 0;
  const shown = s => Reveal.getCurrentSlide()?.contains(s.root);
  function refresh() {
    if (!queued) requestAnimationFrame(frame);
    queued = true;
  }
  function frame(now) {
    queued = false;
    if (gl.isContextLost()) return;
    const step = Math.min(now - last, 100);
    last = now;
    for (const s of states) {
      if (!shown(s)) continue;
      if (s.spin) {
        s.yaw += step * 0.0005;
        refresh();
      }
      if (!s.root.classList.contains('live')) s.root.classList.add('live');
      draw(s);
    }
  }

  function turn(s, dx, dy) {
    s.yaw -= dx;
    s.pitch = Math.max(-1.55, Math.min(1.55, s.pitch + dy));
  }
  function zoom(s, factor) {
    s.distance = Math.max(0.05, Math.min(20, s.distance * factor));
  }
  function pan(s, dx, dy) {
    const unit = 2 * s.distance * Math.tan(s.fov / 2) / s.canvas.getBoundingClientRect().height;
    const [right, up] = axes(s);
    s.target = s.target.map((v, i) => Math.max(-2, Math.min(2, v + (dy * up[i] - dx * right[i]) * unit)));
  }
  function spin(s, on) {
    s.spin = on;
    s.root.querySelector('[data-act=spin]').setAttribute('aria-pressed', on);
  }

  function attach(root) {
    const d = root.dataset;
    const color = getComputedStyle(root).getPropertyValue('--paper').trim();
    const home = {
      yaw: d.yaw * radians, pitch: d.pitch * radians, distance: +d.distance, target: [0, 0, 0],
    };
    const s = {
      ...home, home, root, canvas: root.querySelector('canvas'), asset: d.asset,
      points: +d.points, triangles: +d.triangles, fov: d.fov * radians, point: +d.point,
      aspect: root.offsetWidth / root.offsetHeight || parseFloat(root.style.width) / parseFloat(root.style.height),
      paper: [1, 3, 5].map(i => parseInt(color.slice(i, i + 2), 16) / 255), spin: false,
    };
    const c = s.canvas, pointers = new Map();
    const used = () => {
      root.classList.add('used');
      refresh();
    };
    // Mouse use must not take keyboard focus, so the arrow keys keep changing slides.
    root.addEventListener('mousedown', e => Reveal.isOverview() || e.preventDefault());
    c.addEventListener('contextmenu', e => e.preventDefault());
    c.addEventListener('pointerdown', e => {
      if (Reveal.isOverview()) return;
      c.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId, e);
      spin(s, false);
      used();
    });
    c.addEventListener('pointermove', e => {
      const before = pointers.get(e.pointerId);
      if (!before) return;
      const dx = e.clientX - before.clientX, dy = e.clientY - before.clientY;
      if (pointers.size === 2) {
        const other = [...pointers.values()].find(p => p.pointerId !== e.pointerId);
        const gap = p => Math.max(1, Math.hypot(p.clientX - other.clientX, p.clientY - other.clientY));
        zoom(s, gap(before) / gap(e));
        pan(s, dx / 2, dy / 2);
      } else if (before.shiftKey || before.buttons & 6) {
        pan(s, dx, dy);
      } else {
        const speed = Math.PI / c.getBoundingClientRect().height;
        turn(s, dx * speed, dy * speed);
      }
      pointers.set(e.pointerId, e);
      refresh();
    });
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
      c.addEventListener(type, e => pointers.delete(e.pointerId));
    }
    c.addEventListener('wheel', e => {
      if (Reveal.isOverview()) return;
      e.preventDefault();
      const lines = e.deltaMode === 1 ? 33 : e.deltaMode === 2 ? 400 : 1;
      zoom(s, Math.exp(Math.max(-300, Math.min(300, e.deltaY * lines)) * 0.0012));
      used();
    }, {passive: false});
    // Reached with Tab: arrows rotate, +/- zoom, 0 resets and Escape hands the keys back.
    c.addEventListener('keydown', e => {
      const moves = {
        ArrowLeft: () => turn(s, -0.1, 0), ArrowRight: () => turn(s, 0.1, 0),
        ArrowUp: () => turn(s, 0, -0.1), ArrowDown: () => turn(s, 0, 0.1),
        '+': () => zoom(s, 0.9), '=': () => zoom(s, 0.9), '-': () => zoom(s, 1.1),
        0: () => Object.assign(s, home), Escape: () => c.blur(),
      };
      if (!moves[e.key] || e.ctrlKey || e.metaKey || e.altKey) return;
      e.preventDefault();
      e.stopPropagation();
      moves[e.key]();
      used();
    });
    const bar = root.querySelector('.bar');
    bar.addEventListener('keydown', e => {
      if (e.key === ' ' || e.key === 'Enter') e.stopPropagation();
    });
    bar.addEventListener('click', e => {
      const act = e.target.dataset.act;
      if (act === 'reset') {
        Object.assign(s, home);
        spin(s, false);
      } else if (act === 'spin') {
        last = performance.now();
        spin(s, !s.spin);
      } else if (act === 'full') {
        if (document.fullscreenElement === root) document.exitFullscreen();
        else root.requestFullscreen?.().catch(() => {});
      }
      refresh();
    });
    return s;
  }

  const states = views.map(attach);
  screen.addEventListener('webglcontextlost', e => {
    e.preventDefault();
    for (const s of states) s.root.classList.remove('live');
  });
  screen.addEventListener('webglcontextrestored', () => setup() && refresh());
  document.addEventListener('fullscreenchange', () => {
    for (const s of states) {
      const full = document.fullscreenElement === s.root;
      s.root.querySelector('[data-act=full]').textContent = full ? 'Exit' : 'Full screen';
    }
    refresh();
  });
  window.addEventListener('resize', refresh);
  Reveal.on('slidechanged', () => {
    const full = document.fullscreenElement;
    if (full?.classList.contains('viewer') && !shown({root: full})) document.exitFullscreen();
    refresh();
  });
  for (const type of ['ready', 'resize', 'slidetransitionend', 'overviewhidden']) Reveal.on(type, refresh);
  if (Reveal.isReady()) refresh();
})();
