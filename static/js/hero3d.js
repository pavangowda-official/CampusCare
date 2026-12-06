/**
 * CampusCare Hero 3D Animation
 * Smooth continuous 3D rotating wireframe geodesic sphere, orbiting cyan telemetry nodes,
 * and floating 3D depth particles on an HTML5 Canvas.
 */
document.addEventListener("DOMContentLoaded", () => {
  const canvas = document.getElementById("hero3dCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");

  function resize() {
    const rect = canvas.parentElement.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.max(300, rect.width) * dpr;
    canvas.height = Math.max(300, rect.height) * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  resize();
  window.addEventListener("resize", resize);

  // Build 3D Fibonacci sphere points
  const nodes = [];
  const N = 64;
  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < N; i++) {
    const y = 1 - (i / (N - 1)) * 2;
    const radiusAtY = Math.sqrt(1 - y * y);
    const theta = goldenAngle * i;
    nodes.push({
      x: Math.cos(theta) * radiusAtY,
      y,
      z: Math.sin(theta) * radiusAtY,
      pulseOffset: i * 0.4,
    });
  }

  // Build connections between nearby 3D nodes
  const edges = [];
  for (let i = 0; i < N; i++) {
    for (let j = i + 1; j < N; j++) {
      const dx = nodes[i].x - nodes[j].x;
      const dy = nodes[i].y - nodes[j].y;
      const dz = nodes[i].z - nodes[j].z;
      const dist = Math.hypot(dx, dy, dz);
      if (dist < 0.62) {
        edges.push([i, j]);
      }
    }
  }

  // Floating ambient 3D particles
  const particles = Array.from({ length: 28 }, (_, i) => ({
    angle: (i / 28) * Math.PI * 2,
    orbit: 1.25 + (i % 5) * 0.14,
    y: ((i % 7) - 3) * 0.22,
    speed: 0.25 + (i % 4) * 0.12,
    size: 1.5 + (i % 3),
  }));

  let mouseX = 0;
  let mouseY = 0;
  canvas.addEventListener("pointermove", (e) => {
    const r = canvas.getBoundingClientRect();
    mouseX = ((e.clientX - r.left) / r.width - 0.5) * 0.45;
    mouseY = ((e.clientY - r.top) / r.height - 0.5) * 0.35;
  });

  function project3D(x, y, z, rotY, rotX, cw, ch) {
    const cy = Math.cos(rotY), sy = Math.sin(rotY);
    const cx = Math.cos(rotX), sx = Math.sin(rotX);

    const x1 = x * cy - z * sy;
    const z1 = x * sy + z * cy;
    const y2 = y * cx - z1 * sx;
    const z2 = y * sx + z1 * cx;

    const scale = Math.min(cw, ch) * 0.34;
    const persp = 3.2 / (3.2 - z2 * 0.85);
    return {
      sx: cw * 0.5 + x1 * scale * persp,
      sy: ch * 0.5 - y2 * scale * persp,
      z: z2,
      persp,
    };
  }

  function animate(ms) {
    const t = ms * 0.001;
    const cw = canvas.clientWidth;
    const ch = canvas.clientHeight;
    ctx.clearRect(0, 0, cw, ch);

    // Subtle radial cyan aura
    const aura = ctx.createRadialGradient(cw * 0.5, ch * 0.5, 10, cw * 0.5, ch * 0.5, cw * 0.55);
    aura.addColorStop(0, "rgba(6, 182, 212, 0.22)");
    aura.addColorStop(0.55, "rgba(19, 49, 92, 0.25)");
    aura.addColorStop(1, "rgba(6, 18, 36, 0)");
    ctx.fillStyle = aura;
    ctx.fillRect(0, 0, cw, ch);

    const rotY = t * 0.42 + mouseX;
    const rotX = 0.28 + Math.sin(t * 0.5) * 0.14 + mouseY;

    const projected = nodes.map((n) => project3D(n.x, n.y, n.z, rotY, rotX, cw, ch));

    // Draw 3D wireframe edges
    for (const [i, j] of edges) {
      const a = projected[i];
      const b = projected[j];
      const depthAlpha = Math.max(0.06, Math.min(0.45, ((a.z + b.z) * 0.5 + 1) * 0.22));
      ctx.strokeStyle = `rgba(34, 211, 238, ${depthAlpha})`;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(a.sx, a.sy);
      ctx.lineTo(b.sx, b.sy);
      ctx.stroke();
    }

    // Draw 3D orbital rings
    for (let rIdx = 0; rIdx < 2; rIdx++) {
      const tilt = rIdx === 0 ? 0.55 : -0.65;
      const ringRot = t * (rIdx === 0 ? 0.55 : -0.4);
      ctx.beginPath();
      for (let s = 0; s <= 64; s++) {
        const ang = (s / 64) * Math.PI * 2;
        const rx = Math.cos(ang) * 1.24;
        const rz = Math.sin(ang) * 1.24;
        const ry = Math.sin(ang + ringRot) * Math.sin(tilt) * 0.6;
        const pt = project3D(rx, ry, rz, rotY * 0.5, rotX, cw, ch);
        if (s === 0) ctx.moveTo(pt.sx, pt.sy);
        else ctx.lineTo(pt.sx, pt.sy);
      }
      ctx.strokeStyle = rIdx === 0 ? "rgba(34, 211, 238, 0.32)" : "rgba(165, 243, 252, 0.2)";
      ctx.lineWidth = 1.2;
      ctx.stroke();
    }

    // Draw 3D sphere vertices
    for (let i = 0; i < projected.length; i++) {
      const p = projected[i];
      const alpha = Math.max(0.2, Math.min(1, (p.z + 1.1) * 0.5));
      const pulse = 1 + Math.sin(t * 2.5 + nodes[i].pulseOffset) * 0.35;
      const radius = (1.8 + (p.z + 1) * 1.1) * pulse;
      ctx.fillStyle = i % 7 === 0 ? `rgba(255, 255, 255, ${alpha})` : `rgba(34, 211, 238, ${alpha})`;
      ctx.beginPath();
      ctx.arc(p.sx, p.sy, radius, 0, Math.PI * 2);
      ctx.fill();
    }

    // Draw orbiting 3D telemetry particles
    for (const part of particles) {
      const a = part.angle + t * part.speed;
      const px = Math.cos(a) * part.orbit;
      const pz = Math.sin(a) * part.orbit;
      const pt = project3D(px, part.y, pz, rotY * 0.4, rotX, cw, ch);
      const alpha = Math.max(0.15, Math.min(0.95, (pt.z + 1.4) * 0.35));
      ctx.fillStyle = `rgba(34, 211, 238, ${alpha})`;
      ctx.beginPath();
      ctx.arc(pt.sx, pt.sy, part.size * pt.persp, 0, Math.PI * 2);
      ctx.fill();
    }

    requestAnimationFrame(animate);
  }
  requestAnimationFrame(animate);
});
