import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import type { Level } from '../api/types';

/**
 * Diorama 3D de una quebrada: el nivel del agua es el nivel de alerta.
 * Blanco y negro puro; el relieve se lee con curvas de nivel.
 */

const WATER_Y: Record<Level, number> = { normal: -0.05, atencion: 0.5, alerta: 1.1, emergencia: 1.8 };
const LABEL: Record<Level, string> = { normal: 'Normal', atencion: 'Atención', alerta: 'Alerta', emergencia: 'Emergencia' };
const SIZE = 12;
const SEG = 96;

const channelX = (z: number) => 1.1 * Math.sin(z * 0.55) + 0.4 * Math.sin(z * 1.3 + 1);

function terrainY(x: number, z: number) {
  const d = Math.abs(x - channelX(z));
  const wall = 1 - Math.exp(-(d * d) / 5.5);
  const ridge = 0.22 * Math.sin(x * 1.7 + z * 0.9) + 0.16 * Math.sin(x * 3.1 - z * 2.3) + 0.1 * Math.sin(z * 2.9 + x * 0.4);
  return wall * (2.4 + ridge * 1.2) + -z * 0.06 + ridge * 0.12;
}

// [z, lado, distancia al cauce]: las más cercanas se inundan primero
const HOUSES: [number, number, number][] = [
  [-3.4, 1, 1.0], [-2.2, -1, 1.5], [-1.0, 1, 1.9], [0.2, -1, 1.1],
  [1.2, 1, 1.6], [2.2, -1, 2.0], [3.2, 1, 1.2], [4.1, -1, 1.7], [-4.4, -1, 1.3],
];

const TERRAIN_VERT = /* glsl */ `
  varying vec3 vPos;
  void main() {
    vPos = position;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;
const TERRAIN_FRAG = /* glsl */ `
  varying vec3 vPos;
  void main() {
    vec3 n = normalize(cross(dFdx(vPos), dFdy(vPos)));
    if (n.y < 0.0) n = -n;
    float lit = dot(n, normalize(vec3(-0.5, 0.9, 0.4)));
    float shade = 0.82 + 0.18 * lit;
    float k = vPos.y * 2.2;
    float minor = 1.0 - clamp(abs(fract(k - 0.5) - 0.5) / max(fwidth(k), 0.0001), 0.0, 1.0);
    float m = vPos.y * 0.44;
    float major = 1.0 - clamp(abs(fract(m - 0.5) - 0.5) / max(fwidth(m), 0.0001) * 0.7, 0.0, 1.0);
    vec3 col = mix(vec3(shade), vec3(0.0), clamp(minor * 0.5 + major * 0.5, 0.0, 1.0));
    gl_FragColor = vec4(col, 1.0);
  }
`;
const WATER_VERT = /* glsl */ `
  varying vec2 vXZ;
  void main() {
    vXZ = position.xz;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;
const WATER_FRAG = /* glsl */ `
  uniform float uTime;
  varying vec2 vXZ;
  void main() {
    float s = fract(vXZ.y * 2.0 + sin(vXZ.x * 1.5 + uTime * 0.8) * 0.25 - uTime * 0.15);
    float stripe = smoothstep(0.0, 0.05, s) * (1.0 - smoothstep(0.05, 0.1, s));
    vec3 deep = vec3(0.141, 0.341, 1.0);
    gl_FragColor = vec4(mix(deep, vec3(1.0), stripe * 0.7), 0.94);
  }
`;

interface Props {
  level: Level;
  className?: string;
  /** El agua sube y baja una vez al cargar, para mostrar qué vigila la app. */
  cycle?: boolean;
  /** Permite girar el modelo arrastrando. */
  interactive?: boolean;
}

export default function Quebrada3D({ level, className, cycle = false, interactive = true }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const target = useRef(WATER_Y[level]);
  const wake = useRef<() => void>(() => undefined);

  useEffect(() => {
    target.current = WATER_Y[level];
    wake.current();
  }, [level]);

  useEffect(() => {
    const el = host.current;
    if (!el) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      return; // sin WebGL: queda el contenedor vacío, la app sigue funcionando
    }
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setClearColor(0xffffff, 0);
    renderer.domElement.style.cssText = 'width:100%;height:100%;display:block;touch-action:pan-y;';
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 100);

    // Terreno
    const tGeo = new THREE.PlaneGeometry(SIZE, SIZE, SEG, SEG);
    tGeo.rotateX(-Math.PI / 2);
    const pos = tGeo.attributes.position;
    for (let i = 0; i < pos.count; i++) pos.setY(i, terrainY(pos.getX(i), pos.getZ(i)));
    tGeo.computeBoundingSphere();
    const tMat = new THREE.ShaderMaterial({ vertexShader: TERRAIN_VERT, fragmentShader: TERRAIN_FRAG });
    scene.add(new THREE.Mesh(tGeo, tMat));

    // Agua
    const wGeo = new THREE.PlaneGeometry(SIZE, SIZE, 1, 1);
    wGeo.rotateX(-Math.PI / 2);
    const wMat = new THREE.ShaderMaterial({
      vertexShader: WATER_VERT,
      fragmentShader: WATER_FRAG,
      transparent: true,
      uniforms: { uTime: { value: 0 } },
    });
    const water = new THREE.Mesh(wGeo, wMat);
    scene.add(water);

    // Casas
    const boxGeo = new THREE.BoxGeometry(0.34, 0.3, 0.34);
    const edgeGeo = new THREE.EdgesGeometry(boxGeo);
    const boxMat = new THREE.MeshBasicMaterial({ color: 0xffffff, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
    const edgeMat = new THREE.LineBasicMaterial({ color: 0x000000 });
    for (const [z, side, d] of HOUSES) {
      const x = channelX(z) + side * d;
      const g = new THREE.Group();
      g.add(new THREE.Mesh(boxGeo, boxMat), new THREE.LineSegments(edgeGeo, edgeMat));
      g.position.set(x, terrainY(x, z) + 0.15, z);
      g.rotation.y = z * 0.7;
      scene.add(g);
    }

    // Cámara y estado
    let az = 0.55;
    let el_ = 0.72;
    let userAz = 0;
    let cur = reduced ? target.current : -0.5;
    let t = 0;
    let visible = true;
    let raf = 0;
    let last = performance.now();
    let dragging = false;
    let px = 0;
    let py = 0;

    const place = () => {
      const a = az + userAz + (reduced ? 0 : Math.sin(t * 0.15) * 0.35);
      const asp = camera.aspect;
      const r = asp < 1 ? 31 : asp > 2.2 ? 23 : asp > 1.4 ? 24 : 20;
      camera.position.set(Math.sin(a) * Math.cos(el_) * r, Math.sin(el_) * r, Math.cos(a) * Math.cos(el_) * r);
      camera.lookAt(0, 0.2, 0);
    };
    const draw = () => {
      place();
      water.position.y = cur;
      wMat.uniforms.uTime.value = t;
      renderer.render(scene, camera);
    };
    const resize = () => {
      const w = el.clientWidth || 1;
      const h = el.clientHeight || 1;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.fov = 32;
      camera.updateProjectionMatrix();
      draw();
    };

    const tick = (now: number) => {
      raf = 0;
      const dt = Math.min((now - last) / 1000, 0.1);
      last = now;
      if (!reduced) t += dt;
      const diff = target.current - cur;
      cur += diff * Math.min(1, dt * 1.6);
      draw();
      const moving = Math.abs(diff) > 0.003;
      if (visible && (!reduced || moving || dragging)) raf = requestAnimationFrame(tick);
    };
    const start = () => {
      if (!raf && visible) {
        last = performance.now();
        raf = requestAnimationFrame(tick);
      }
    };
    wake.current = start;

    const ro = new ResizeObserver(resize);
    ro.observe(el);
    const io = new IntersectionObserver(([e]) => {
      visible = e.isIntersecting;
      if (visible) start();
    });
    io.observe(el);

    const down = (e: PointerEvent) => {
      dragging = true;
      px = e.clientX;
      py = e.clientY;
      renderer.domElement.setPointerCapture(e.pointerId);
    };
    const move = (e: PointerEvent) => {
      if (!dragging) return;
      userAz -= (e.clientX - px) * 0.006;
      el_ = Math.min(1.1, Math.max(0.28, el_ + (e.clientY - py) * 0.004));
      px = e.clientX;
      py = e.clientY;
      start();
    };
    const up = () => { dragging = false; };
    if (interactive) {
      renderer.domElement.addEventListener('pointerdown', down);
      renderer.domElement.addEventListener('pointermove', move);
      renderer.domElement.addEventListener('pointerup', up);
      renderer.domElement.addEventListener('pointercancel', up);
    }

    // Momento de entrada: el agua sube y vuelve a su nivel real
    const timers: number[] = [];
    if (cycle && !reduced) {
      const real = target.current;
      target.current = WATER_Y.atencion;
      timers.push(window.setTimeout(() => { target.current = WATER_Y.alerta; start(); }, 900));
      timers.push(window.setTimeout(() => { target.current = real; start(); }, 2600));
    }

    resize();
    start();

    return () => {
      wake.current = () => undefined;
      timers.forEach(clearTimeout);
      if (raf) cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      tGeo.dispose(); wGeo.dispose(); boxGeo.dispose(); edgeGeo.dispose();
      tMat.dispose(); wMat.dispose(); boxMat.dispose(); edgeMat.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [cycle, interactive]);

  return (
    <div
      ref={host}
      className={className}
      role="img"
      aria-label={`Modelo 3D de una quebrada. La altura del agua representa el nivel de alerta, ahora ${LABEL[level]}.`}
    />
  );
}
