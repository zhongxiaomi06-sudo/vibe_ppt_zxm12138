/* Miyu Design · optional Three.js adapter. No scene content, network or render loop. */
(() => {
  "use strict";
  const active = new Set();
  function number(n, key, min = -Infinity, max = Infinity) {
    if (!Number.isFinite(n) || n < min || n > max) throw new RangeError(key);
    return n;
  }
  const size = n => number(n, "dimension", Number.EPSILON);
  const xyz = (x, y, z) => [x, y, z].map(v => number(v, "position"));
  const round = v => Number(v.toFixed(5));

  function space({ mount = document.body, eye = [1, .7, 1], fov = 42,
                   lights = true, shadows = true } = {}) {
    const T = window.THREE;
    if (!T) throw new Error("Load Three.js before calling Miyu.space()");
    if (typeof mount === "string") mount = document.querySelector(mount);
    if (!(mount instanceof HTMLElement)) throw new TypeError("mount");
    const origin = new T.Vector3(...xyz(...eye));
    if (!origin.length()) throw new RangeError("eye");
    const view = new T.Spherical().setFromVector3(origin.normalize()).makeSafe();
    const home = view.clone();
    const scene = new T.Scene();
    const camera = new T.PerspectiveCamera(number(fov, "fov", 1, 175), 1);
    const existing = mount instanceof HTMLCanvasElement;
    const renderer = new T.WebGLRenderer({
      antialias: true, alpha: true, ...(existing ? {canvas: mount} : {})
    });
    const canvas = renderer.domElement;
    const restore = [];
    const owned = new Set();
    const colors = new Map(), geometries = new Map();
    const helpers = new WeakSet();
    const events = new AbortController();
    const pointers = new Map();
    const watch = (el, type, fn) =>
      el.addEventListener(type, fn, {signal: events.signal, passive: false});
    function style(el, prop, value) {
      const before = el.style[prop];
      el.style[prop] = value;
      restore.push(() => { if (el.style[prop] === value) el.style[prop] = before; });
    }
    if (!existing) {
      const body = mount === document.body;
      if (!body && getComputedStyle(mount).position === "static") style(mount, "position", "relative");
      Object.assign(canvas.style, {
        position: body ? "fixed" : "absolute", inset: "0", width: "100%", height: "100%", display: "block"
      });
      mount.appendChild(canvas);
      canvas.tabIndex = 0;
    }
    style(canvas, "touchAction", "none");
    renderer.shadowMap.enabled = !!shadows;
    renderer.shadowMap.type = T.PCFSoftShadowMap;
    let key, ground;
    if (lights) {
      key = new T.DirectionalLight(0xffffff, 2.2);
      key.castShadow = !!shadows;
      key.shadow.mapSize.set(1024, 1024);
      scene.add(new T.HemisphereLight(0xffffff, 0xffffff, 1.6), key, key.target);
    }

    function mat(spec = 0xffffff) {
      if (spec?.isMaterial) return spec;
      if (colors.has(spec)) return colors.get(spec);
      const color = typeof spec === "string" || typeof spec === "number";
      const params = spec?.isTexture ? {map: spec} : color || spec?.isColor ? {color: spec} : spec;
      const m = new T.MeshStandardMaterial(params);
      if (color) colors.set(spec, m);
      owned.add(m);
      return m;
    }

    function texture(w, h, paint) {
      const input = w instanceof HTMLCanvasElement;
      const c = input ? w : document.createElement("canvas");
      const limit = renderer.capabilities.maxTextureSize;
      for (const n of (input ? [c.width, c.height] : [w, h])) {
        if (!Number.isInteger(n)) throw new RangeError("texture size");
        number(n, "texture size", 1, limit);
      }
      if (!input) {
        if (w * h > 16777216) throw new RangeError("texture area");
        c.width = w;
        c.height = h;
        paint(c.getContext("2d"), w, h);
      }
      const t = new T.CanvasTexture(c);
      t.colorSpace = T.SRGBColorSpace;
      t.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
      owned.add(t);
      return t;
    }

    function attach(object, x = 0, y = 0, z = 0, parent = scene) {
      if (!parent?.isObject3D) throw new TypeError("parent");
      object.position.set(...xyz(x, y, z));
      parent.add(object);
      return object;
    }
    function mesh(type, dims, spec, pos) {
      const id = type + "/" + dims.join("/");
      if (!geometries.has(id)) {
        const g = new T[type](...dims);
        geometries.set(id, g);
        owned.add(g);
      }
      const m = new T.Mesh(geometries.get(id), mat(spec));
      m.castShadow = m.receiveShadow = !!shadows;
      return attach(m, ...pos);
    }

    // Transform the eight local bounds corners per visible drawable. Never fit
    // the wrapping world AABB, which wastes space for rotated or sparse groups.
    function measure(root) {
      root.updateWorldMatrix(true, true);
      const boxes = [], bounds = new T.Box3();
      root.traverseVisible(obj => {
        if (!obj.geometry || helpers.has(obj) || obj.material?.visible === false) return;
        const src = obj.isInstancedMesh || obj.isSkinnedMesh ? obj : obj.geometry;
        if (!src.boundingBox || src !== obj.geometry) src.computeBoundingBox();
        const box = src.boundingBox;
        if (!box || box.isEmpty()) return;
        const corners = [];
        for (let i = 0; i < 8; i++) {
          const p = new T.Vector3((i&1 ? box.min : box.max).x,
            (i&2 ? box.min : box.max).y, (i&4 ? box.min : box.max).z);
          p.applyMatrix4(obj.matrixWorld);
          xyz(p.x, p.y, p.z);
          bounds.expandByPoint(p);
          corners.push(p);
        }
        boxes.push({obj, corners});
      });
      return {boxes, bounds};
    }

    let focus = scene, pad = 1.12, fitted, width, height, dpr;
    const center = new T.Vector3();
    let span = 1;
    function updateLight() {
      if (key) {
        key.position.set(.5, 1, .4).normalize().multiplyScalar(2 * span).add(center);
        key.target.position.copy(center);
        const r = .8 * span;
        Object.assign(key.shadow.camera, {
          left: -r, right: r, top: r, bottom: -r, near: .1 * span, far: 4 * span
        });
        key.shadow.camera.updateProjectionMatrix();
        key.shadow.normalBias = span * .0007;
        key.shadow.bias = -.00008;
      }
      if (ground) {
        ground.position.copy(center);
        ground.position.y = fitted.bounds.min.y - .0001 * span;
        ground.scale.setScalar(3 * span);
      }
    }

    function render() {
      camera.updateProjectionMatrix();
      renderer.render(scene, camera);
    }
    function frame() {
      if (!fitted) return;
      // For each camera-relative corner, d >= z + |x|/tan(horizontal fov/2)
      // and the corresponding vertical constraint. Zoom is a user override.
      const eye = new T.Vector3().setFromSpherical(view);
      camera.position.copy(center).addScaledVector(eye, span);
      camera.lookAt(center);
      const inverse = camera.quaternion.clone().invert();
      const ty = Math.tan(camera.fov * Math.PI / 360) / pad, tx = ty * camera.aspect;
      const q = new T.Vector3();
      let distance = .001 * span;
      for (const {corners} of fitted.boxes) {
        for (const p of corners) {
          q.subVectors(p, center).applyQuaternion(inverse);
          distance = Math.max(distance, q.z + Math.max(Math.abs(q.x)/tx, Math.abs(q.y)/ty, .01 * span));
        }
      }
      camera.position.copy(center).addScaledVector(eye, distance);
      camera.near = span * .001;
      camera.far = distance + span * 10;
      render();
    }
    function resize() {
      const w = canvas.clientWidth, h = canvas.clientHeight;
      const ratio = Math.min(2, window.devicePixelRatio || 1, 8192 / Math.max(w, h, 1));
      if (w === width && h === height && ratio === dpr) return;
      width = w; height = h; dpr = ratio;
      if (w && h) {
        renderer.setPixelRatio(ratio);
        renderer.setSize(w, h, false);
        camera.aspect = w / h;
        frame();
      }
    }
    function fit(object = scene, margin = 1.12) {
      if (!object?.isObject3D) throw new TypeError("fit object");
      number(margin, "margin", 1);
      const next = measure(object);
      const diagonal = next.bounds.getSize(new T.Vector3()).length();
      if (!Number.isFinite(diagonal) || !diagonal) throw new RangeError("empty geometry");
      focus = object;
      pad = margin;
      fitted = next;
      span = diagonal;
      fitted.bounds.getCenter(center);
      camera.zoom = 1;
      updateLight();
      resize();
      frame();
    }
    function reset() {
      view.copy(home);
      fit(focus, pad);
    }
    function contact(opacity = .2) {
      number(opacity, "opacity", 0, 1);
      if (!ground) {
        ground = new T.Mesh(new T.PlaneGeometry(), new T.ShadowMaterial());
        owned.add(ground.geometry);
        owned.add(ground.material);
        ground.rotation.x = -Math.PI / 2;
        ground.receiveShadow = true;
        helpers.add(ground);
        scene.add(ground);
      }
      ground.material.opacity = opacity;
      if (fitted) { updateLight(); render(); }
      return ground;
    }

    function orbit(dx, dy) {
      view.theta -= dx;
      view.phi -= dy;
      view.makeSafe();
      frame();
    }
    function zoom(factor) {
      camera.zoom = T.MathUtils.clamp(camera.zoom * factor, .2, 8);
      frame();
    }
    watch(canvas, "pointerdown", e => {
      if (e.button !== 0) return;
      pointers.set(e.pointerId, e);
      canvas.setPointerCapture(e.pointerId);
    });
    const separation = () => {
      const [a,b] = pointers.values();
      return Math.max(1, Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY));
    };
    watch(canvas, "pointermove", e => {
      const prev = pointers.get(e.pointerId);
      if (!prev) return;
      const gap = pointers.size === 2 ? separation() : 0;
      pointers.set(e.pointerId, e);
      if (gap) zoom(separation()/gap);
      else if (pointers.size === 1) {
        const k = Math.PI / Math.max(width, height, 1);
        orbit(k * (e.clientX - prev.clientX), k * (e.clientY - prev.clientY));
      }
    });
    for (const t of ["pointerup", "pointercancel", "lostpointercapture"])
      watch(canvas, t, e => pointers.delete(e.pointerId));
    watch(canvas, "wheel", e => {
      e.preventDefault();
      zoom(Math.exp(-e.deltaY * [1,16,height][e.deltaMode] * .001));
    });
    watch(canvas, "dblclick", reset);
    watch(canvas, "keydown", e => {
      const action = ({ArrowLeft: () => orbit(-.1,0), ArrowRight: () => orbit(.1,0),
        ArrowUp: () => orbit(0,-.1), ArrowDown: () => orbit(0,.1), "+": () => zoom(1.2),
        "-": () => zoom(1/1.2), Home: reset})[e.key];
      if (action) { e.preventDefault(); action(); }
    });

    function report() {
      const {boxes, bounds} = measure(focus);
      const materials = new Set(), textures = new Set(), issues = [];
      let clipped = 0, meshes = 0, triangles = 0;
      const projected = new T.Box3();
      camera.updateMatrixWorld();
      for (const {obj, corners} of boxes) {
        if (obj.isMesh) {
          meshes++;
          const g = obj.geometry;
          triangles += Math.floor((g.index || g.attributes.position).count / 3)
            * (obj.isInstancedMesh ? obj.count : 1);
        }
        for (const m of [obj.material].flat()) {
          if (!m) continue;
          materials.add(m);
          for (const v of Object.values(m)) if (v?.isTexture) textures.add(v);
        }
        let outside = false;
        for (const p of corners) {
          p.project(camera);
          if (!(Math.max(Math.abs(p.x), Math.abs(p.y), Math.abs(p.z)) <= 1.00001)) outside = true;
          if (Number.isFinite(p.x) && Number.isFinite(p.y)) projected.expandByPoint(p);
        }
        if (outside) clipped++;
      }
      if (!width || !height) issues.push("viewport");
      if (!boxes.length) issues.push("empty");
      if (!fitted) issues.push("unfitted");
      if (clipped) issues.push("clipped");
      if (renderer.getContext().isContextLost()) issues.push("context-lost");
      const p = projected.getSize(new T.Vector3());
      return {ok: !issues.length, issues, width, height, meshes, triangles, clipped,
        coverage: [round(p.x/2), round(p.y/2)], bounds: bounds.getSize(new T.Vector3()).toArray().map(round),
        textures: textures.size, materials: materials.size, zoom: round(camera.zoom)};
    }

    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    watch(window, "resize", resize);
    resize();
    active.add(report);
    function dispose() {
      active.delete(report);
      events.abort();
      observer.disconnect();
      pointers.clear();
      for (const item of owned) item.dispose();
      key?.shadow.dispose();
      renderer.dispose();
      if (!existing) canvas.remove();
      restore.forEach(fn => fn());
    }
    return {scene, camera, renderer, mat, texture, png: t => t.image.toDataURL("image/png"),
      group: (...pos) => attach(new T.Group(), ...pos),
      box: (w,h,d,m,...pos) => mesh("BoxGeometry", [size(w),size(h),size(d)], m, pos),
      cyl: (a,b,h,m,...pos) => {
        number(a, "top radius", 0);
        number(b, "bottom radius", 0);
        size(a+b);
        return mesh("CylinderGeometry", [a,b,size(h),32], m, pos);
      },
      ball: (r,m,...pos) => mesh("SphereGeometry", [size(r),32,20], m, pos),
      fit, contact, reset, render, report, dispose};
  }
  space.reports = () => Array.from(active, fn => fn());
  (window.Miyu ||= {}).space = space;
})();
