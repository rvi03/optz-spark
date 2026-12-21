'use client';

import { useEffect, useRef, type ReactElement } from 'react';

interface StoryLayer {
  idx: number;
  y: number;
  tag: string;
  sub: string;
  isWarn: boolean;
}

interface GridCell {
  ix: number;
  iz: number;
  cx: number;
  cz: number;
}

interface Point2D {
  x: number;
  y: number;
}

type Rgb = [number, number, number];

const STORY_LAYERS: readonly StoryLayer[] = [
  {
    idx: 0,
    y: -1.17,
    tag: '01  OBSERVE',
    sub: 'SKEWED WORKLOAD · 19.4x',
    isWarn: true,
  },
  {
    idx: 1,
    y: -0.39,
    tag: '02  ANALYZE',
    sub: 'DIAGNOSE BOTTLENECK',
    isWarn: false,
  },
  {
    idx: 2,
    y: 0.39,
    tag: '03  OPTIMIZE',
    sub: 'AQE SPLIT & REBALANCE',
    isWarn: false,
  },
  {
    idx: 3,
    y: 1.17,
    tag: '04  ACCELERATE',
    sub: 'BALANCED · 4.6x SPEEDUP',
    isWarn: false,
  },
];

const CELLS: readonly GridCell[] = (() => {
  const arr: GridCell[] = [];
  for (let ix = 0; ix < 4; ix += 1) {
    for (let iz = 0; iz < 4; iz += 1) {
      arr.push({ ix, iz, cx: -0.75 + ix * 0.5, cz: -0.75 + iz * 0.5 });
    }
  }
  arr.sort((a, b) => a.ix + a.iz - (b.ix + b.iz));
  return arr;
})();

function rgba(rgb: Rgb, alpha: number): string {
  const clamped = Math.max(0, Math.min(1, alpha));
  return `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${clamped.toFixed(3)})`;
}

function mixRgb(base: Rgb, tint: Rgb, amount: number): string {
  const k = Math.max(0, Math.min(1, amount));
  const r = Math.round(base[0] + (tint[0] - base[0]) * k);
  const g = Math.round(base[1] + (tint[1] - base[1]) * k);
  const b = Math.round(base[2] + (tint[2] - base[2]) * k);
  return `rgb(${r},${g},${b})`;
}

/**
 * Compact 3D isometric Spark workload optimization canvas reacting to theme changes.
 */
export function IsometricStackCanvas(): ReactElement {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) {
      return undefined;
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) {
      return undefined;
    }

    let simTime = 0;
    let activeLayer = 2;
    let layerTimer = 0;
    const focusWeights: [number, number, number, number] = [0, 0, 1, 0];
    let lastTs = performance.now();
    let rafId = 0;

    const drawIsoBlock = (
      iso: (x: number, y: number, z: number) => Point2D,
      gx: number,
      gz: number,
      plateY: number,
      halfCell: number,
      height: number,
      bgRgb: Rgb,
      tintRgb: Rgb,
      intensity: number,
      edgeCol: string
    ): void => {
      const x0 = gx - halfCell;
      const x1 = gx + halfCell;
      const z0 = gz - halfCell;
      const z1 = gz + halfCell;
      const b1 = iso(x1, plateY, z0);
      const b2 = iso(x1, plateY, z1);
      const b3 = iso(x0, plateY, z1);
      const t0 = iso(x0, plateY + height, z0);
      const t1 = iso(x1, plateY + height, z0);
      const t2 = iso(x1, plateY + height, z1);
      const t3 = iso(x0, plateY + height, z1);

      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';

      ctx.fillStyle = mixRgb(bgRgb, tintRgb, intensity * 0.28);
      ctx.beginPath();
      ctx.moveTo(b3.x, b3.y);
      ctx.lineTo(b2.x, b2.y);
      ctx.lineTo(t2.x, t2.y);
      ctx.lineTo(t3.x, t3.y);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = mixRgb(bgRgb, tintRgb, intensity * 0.18);
      ctx.beginPath();
      ctx.moveTo(b2.x, b2.y);
      ctx.lineTo(b1.x, b1.y);
      ctx.lineTo(t1.x, t1.y);
      ctx.lineTo(t2.x, t2.y);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = mixRgb(bgRgb, tintRgb, intensity * 0.44);
      ctx.beginPath();
      ctx.moveTo(t0.x, t0.y);
      ctx.lineTo(t1.x, t1.y);
      ctx.lineTo(t2.x, t2.y);
      ctx.lineTo(t3.x, t3.y);
      ctx.closePath();
      ctx.fill();

      ctx.strokeStyle = edgeCol;
      ctx.lineWidth = 0.85;
      ctx.beginPath();
      ctx.moveTo(t0.x, t0.y);
      ctx.lineTo(t1.x, t1.y);
      ctx.lineTo(t2.x, t2.y);
      ctx.lineTo(t3.x, t3.y);
      ctx.closePath();
      ctx.moveTo(t3.x, t3.y);
      ctx.lineTo(b3.x, b3.y);
      ctx.lineTo(b2.x, b2.y);
      ctx.lineTo(b1.x, b1.y);
      ctx.lineTo(t1.x, t1.y);
      ctx.moveTo(t2.x, t2.y);
      ctx.lineTo(b2.x, b2.y);
      ctx.stroke();
    };

    const renderFrame = (now: number): void => {
      const dt = Math.min(0.05, (now - lastTs) / 1000);
      lastTs = now;
      simTime += dt;
      layerTimer += dt;
      if (layerTimer >= 3.0) {
        layerTimer = 0;
        activeLayer = (activeLayer + 1) % 4;
      }

      for (let i = 0; i < 4; i += 1) {
        const target = i === activeLayer ? 1 : 0;
        const current = focusWeights[i] ?? 0;
        focusWeights[i] = current + (target - current) * Math.min(1, dt * 7);
      }

      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas.getBoundingClientRect();
      const width = Math.max(1, rect.width);
      const height = Math.max(1, rect.height);
      const pw = Math.round(width * dpr);
      const ph = Math.round(height * dpr);
      if (canvas.width !== pw || canvas.height !== ph) {
        canvas.width = pw;
        canvas.height = ph;
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      const dark =
        document.documentElement.getAttribute('data-color-mode') !== 'light';
      const bgRgb: Rgb = dark ? [10, 10, 10] : [248, 243, 235];
      const ink: Rgb = dark ? [236, 236, 236] : [30, 27, 24];
      const acc: Rgb = dark ? [182, 220, 184] : [37, 111, 62];
      const warn: Rgb = dark ? [226, 184, 155] : [180, 83, 42];

      ctx.clearRect(0, 0, width, height);

      const cx = width * 0.36;
      const cy = height * 0.58;
      const size = Math.min(width * 0.19, height * 0.176);

      const iso = (x: number, y: number, z: number): Point2D => ({
        x: cx + (x - z) * size * 0.866,
        y: cy + (x + z) * size * 0.355 - y * size,
      });

      const corners: readonly [number, number][] = [
        [-1, -1],
        [1, -1],
        [-1, 1],
      ];
      for (const [rx, rz] of corners) {
        const bot = iso(rx, -1.36, rz);
        const top = iso(rx, 1.42, rz);
        ctx.strokeStyle = rgba(ink, dark ? 0.08 : 0.11);
        ctx.setLineDash([2.5, 5]);
        ctx.lineWidth = 0.85;
        ctx.beginPath();
        ctx.moveTo(bot.x, bot.y);
        ctx.lineTo(top.x, top.y);
        ctx.stroke();
      }
      ctx.setLineDash([]);

      for (const layer of STORY_LAYERS) {
        const focus = focusWeights[layer.idx] ?? 0;
        const isActive = focus > 0.5;
        const fy =
          layer.y +
          Math.sin(simTime * 0.75 + layer.idx * 1.1) * 0.016 +
          focus * 0.028;
        const p0 = iso(-1, fy, -1);
        const p1 = iso(1, fy, -1);
        const p2 = iso(1, fy, 1);
        const p3 = iso(-1, fy, 1);
        const thick = 6 + focus * 2.2;
        const col = layer.isWarn ? warn : acc;

        const p1b: Point2D = { x: p1.x, y: p1.y + thick };
        const p2b: Point2D = { x: p2.x, y: p2.y + thick };
        const p3b: Point2D = { x: p3.x, y: p3.y + thick };

        ctx.fillStyle = isActive
          ? mixRgb(bgRgb, col, dark ? 0.18 : 0.22)
          : mixRgb(bgRgb, ink, dark ? 0.08 : 0.09);
        ctx.beginPath();
        ctx.moveTo(p3.x, p3.y);
        ctx.lineTo(p2.x, p2.y);
        ctx.lineTo(p2b.x, p2b.y);
        ctx.lineTo(p3b.x, p3b.y);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = isActive
          ? mixRgb(bgRgb, col, dark ? 0.12 : 0.15)
          : mixRgb(bgRgb, ink, dark ? 0.05 : 0.06);
        ctx.beginPath();
        ctx.moveTo(p2.x, p2.y);
        ctx.lineTo(p1.x, p1.y);
        ctx.lineTo(p1b.x, p1b.y);
        ctx.lineTo(p2b.x, p2b.y);
        ctx.closePath();
        ctx.fill();

        let topFill = dark
          ? 'rgba(14, 14, 14, 0.88)'
          : 'rgba(250, 250, 251, 0.92)';
        if (isActive && layer.isWarn) {
          topFill = dark
            ? 'rgba(24, 18, 15, 0.92)'
            : 'rgba(253, 245, 241, 0.94)';
        } else if (isActive) {
          topFill = dark
            ? 'rgba(18, 24, 19, 0.92)'
            : 'rgba(242, 248, 244, 0.94)';
        }
        ctx.fillStyle = topFill;
        ctx.beginPath();
        ctx.moveTo(p0.x, p0.y);
        ctx.lineTo(p1.x, p1.y);
        ctx.lineTo(p2.x, p2.y);
        ctx.lineTo(p3.x, p3.y);
        ctx.closePath();
        ctx.fill();

        ctx.strokeStyle = rgba(
          isActive ? col : ink,
          isActive ? 0.22 : dark ? 0.08 : 0.1
        );
        ctx.lineWidth = 0.75;
        for (const g of [-0.5, 0, 0.5]) {
          const a1 = iso(g, fy, -1);
          const a2 = iso(g, fy, 1);
          ctx.beginPath();
          ctx.moveTo(a1.x, a1.y);
          ctx.lineTo(a2.x, a2.y);
          ctx.stroke();
          const b1 = iso(-1, fy, g);
          const b2 = iso(1, fy, g);
          ctx.beginPath();
          ctx.moveTo(b1.x, b1.y);
          ctx.lineTo(b2.x, b2.y);
          ctx.stroke();
        }

        ctx.strokeStyle = rgba(
          isActive ? col : ink,
          isActive ? 0.84 : dark ? 0.24 : 0.26
        );
        ctx.lineWidth = isActive ? 1.3 : 0.95;
        ctx.beginPath();
        ctx.moveTo(p0.x, p0.y);
        ctx.lineTo(p1.x, p1.y);
        ctx.lineTo(p2.x, p2.y);
        ctx.lineTo(p3.x, p3.y);
        ctx.closePath();
        ctx.stroke();

        if (layer.idx === 0) {
          for (const c of CELLS) {
            const isHot =
              (c.ix === 1 && c.iz === 2) || (c.ix === 2 && c.iz === 2);
            const hBlock = isHot
              ? c.ix === 1
                ? 0.29 + Math.sin(simTime * 2) * 0.02
                : 0.19
              : 0.028 + ((c.ix * 3 + c.iz) % 3) * 0.01;
            const bCol = isHot ? warn : ink;
            const intensity = (isHot ? 0.92 : 0.22) * (0.62 + 0.38 * focus);
            drawIsoBlock(
              iso,
              c.cx,
              c.cz,
              fy,
              0.155,
              hBlock,
              bgRgb,
              bCol,
              intensity,
              rgba(bCol, (isHot ? 0.78 : 0.22) * (0.62 + 0.38 * focus))
            );
          }
        } else if (layer.idx === 1) {
          const scanPos = Math.sin(simTime) * 0.92;
          const sA = iso(scanPos, fy, -1);
          const sB = iso(scanPos, fy, 1);
          ctx.strokeStyle = rgba(acc, 0.8 * (0.5 + 0.5 * focus));
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(sA.x, sA.y);
          ctx.lineTo(sB.x, sB.y);
          ctx.stroke();

          const t0 = iso(-0.46, fy, 0.04);
          const t1 = iso(-0.04, fy, 0.04);
          const t2 = iso(-0.04, fy, 0.46);
          const t3 = iso(-0.46, fy, 0.46);
          ctx.strokeStyle = rgba(warn, 0.9 * (0.5 + 0.5 * focus));
          ctx.beginPath();
          ctx.moveTo(t0.x, t0.y);
          ctx.lineTo(t1.x, t1.y);
          ctx.lineTo(t2.x, t2.y);
          ctx.lineTo(t3.x, t3.y);
          ctx.closePath();
          ctx.stroke();
        } else if (layer.idx === 2) {
          for (const c of CELLS) {
            const distFromHot = Math.hypot(c.cx + 0.25, c.cz - 0.25);
            const ripple =
              0.5 + 0.5 * Math.sin(simTime * 1.7 - distFromHot * 2.8);
            const hMid =
              0.068 +
              (1 - Math.min(1, distFromHot * 0.58)) *
                0.072 *
                (0.65 + 0.35 * ripple);
            const isSplitting = distFromHot < 0.72;
            const bCol = isSplitting ? acc : ink;
            const intensity =
              (isSplitting ? 0.72 : 0.26) * (0.58 + 0.42 * focus);
            drawIsoBlock(
              iso,
              c.cx,
              c.cz,
              fy,
              0.148,
              hMid,
              bgRgb,
              bCol,
              intensity,
              rgba(bCol, (isSplitting ? 0.72 : 0.24) * (0.58 + 0.42 * focus))
            );
          }
        } else {
          for (const c of CELLS) {
            const wave =
              Math.sin(simTime * 1.25 - (c.ix + c.iz) * 0.45) * 0.008;
            const intensity = 0.74 * (0.58 + 0.42 * focus);
            drawIsoBlock(
              iso,
              c.cx,
              c.cz,
              fy,
              0.152,
              0.088 + wave,
              bgRgb,
              acc,
              intensity,
              rgba(acc, 0.72 * (0.58 + 0.42 * focus))
            );
          }
        }

        const endX = p1.x + 28;
        ctx.strokeStyle = rgba(isActive ? col : ink, isActive ? 0.75 : 0.22);
        ctx.lineWidth = isActive ? 1.15 : 0.85;
        ctx.beginPath();
        ctx.moveTo(p1.x, p1.y);
        ctx.lineTo(endX, p1.y);
        ctx.stroke();

        ctx.fillStyle = rgba(isActive ? col : ink, isActive ? 0.98 : 0.34);
        ctx.beginPath();
        ctx.arc(endX, p1.y, isActive ? 2.4 : 1.6, 0, Math.PI * 2);
        ctx.fill();

        ctx.textAlign = 'left';
        ctx.font = '500 10px "IBM Plex Mono", monospace';
        ctx.fillStyle = rgba(isActive ? col : ink, isActive ? 0.98 : 0.46);
        ctx.fillText(layer.tag, endX + 10, p1.y - 2);

        ctx.font = '9px "IBM Plex Mono", monospace';
        ctx.fillStyle = rgba(ink, isActive ? 0.68 : 0.3);
        ctx.fillText(layer.sub, endX + 10, p1.y + 10);
      }

      rafId = window.requestAnimationFrame(renderFrame);
    };

    rafId = window.requestAnimationFrame(renderFrame);
    return () => window.cancelAnimationFrame(rafId);
  }, []);

  return (
    <canvas
      ref={canvasRef}
      className="w-full h-full block"
      aria-label="Isometric Spark 3.5 optimization pipeline"
    />
  );
}
