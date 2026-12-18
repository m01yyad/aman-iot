import { memo, type ReactElement } from "react";

/**
 * Original schematic floor plan (1200 x 760 map units) loosely inspired by the
 * courtyards, arcades and gates of a large mosque precinct. It is a conceptual
 * demonstration layout - NOT an architectural plan and NOT to scale.
 */

export const MAP_W = 1200;
export const MAP_H = 760;

function star(cx: number, cy: number, r1: number, r2: number, points: number, rot = 0): string {
  const pts: string[] = [];
  for (let i = 0; i < points * 2; i++) {
    const r = i % 2 === 0 ? r1 : r2;
    const a = rot + (Math.PI * i) / points;
    pts.push(`${(cx + r * Math.cos(a)).toFixed(1)},${(cy + r * Math.sin(a)).toFixed(1)}`);
  }
  return pts.join(" ");
}

function octagon(cx: number, cy: number, r: number): string {
  return star(cx, cy, r, r, 4, Math.PI / 8);
}

const label = { fill: "var(--map-text)", fontSize: 11, letterSpacing: 1.2, fontWeight: 500 } as const;

function Gate({ x, y, side, name }: { x: number; y: number; side: "top" | "bottom" | "left" | "right"; name: string }) {
  const horizontal = side === "top" || side === "bottom";
  const w = 54;
  const lx = horizontal ? x : side === "left" ? x + 26 : x - 26;
  const ly = horizontal ? (side === "bottom" ? y - 16 : y + 22) : y - 38;
  return (
    <g>
      {/* opening in the wall */}
      {horizontal ? (
        <rect x={x - w / 2} y={y - 5} width={w} height={10} fill="var(--map-bg)" />
      ) : (
        <rect x={x - 5} y={y - w / 2} width={10} height={w} fill="var(--map-bg)" />
      )}
      {/* gate posts */}
      {horizontal ? (
        <>
          <rect x={x - w / 2 - 5} y={y - 8} width={6} height={16} fill="var(--map-pattern)" opacity={0.75} rx={1} />
          <rect x={x + w / 2 - 1} y={y - 8} width={6} height={16} fill="var(--map-pattern)" opacity={0.75} rx={1} />
        </>
      ) : (
        <>
          <rect x={x - 8} y={y - w / 2 - 5} width={16} height={6} fill="var(--map-pattern)" opacity={0.75} rx={1} />
          <rect x={x - 8} y={y + w / 2 - 1} width={16} height={6} fill="var(--map-pattern)" opacity={0.75} rx={1} />
        </>
      )}
      <text x={lx} y={ly} textAnchor="middle" {...label} fontSize={10.5} fill="var(--map-pattern)" opacity={0.95}>
        {name}
      </text>
    </g>
  );
}

function FloorPlanImpl() {
  const columns: ReactElement[] = [];
  // Prayer hall column grid
  for (let row = 0; row < 6; row++) {
    for (let col = 0; col < 31; col++) {
      columns.push(<circle key={`h${row}-${col}`} cx={150 + col * 30} cy={92 + row * 26} r={2.3} fill="var(--map-detail)" />);
    }
  }
  // Side arcades
  for (let i = 0; i < 13; i++) {
    columns.push(<circle key={`l${i}`} cx={140} cy={312 + i * 24} r={2.3} fill="var(--map-detail)" />);
    columns.push(<circle key={`l2${i}`} cx={112} cy={312 + i * 24} r={2.3} fill="var(--map-detail)" />);
    columns.push(<circle key={`r${i}`} cx={1060} cy={312 + i * 24} r={2.3} fill="var(--map-detail)" />);
    columns.push(<circle key={`r2${i}`} cx={1088} cy={312 + i * 24} r={2.3} fill="var(--map-detail)" />);
  }
  // Southern arcade
  for (let i = 0; i < 33; i++) {
    columns.push(<circle key={`s${i}`} cx={120 + i * 30} cy={648} r={2.3} fill="var(--map-detail)" />);
  }

  const canopies: ReactElement[] = [];
  const canopyXs = [268, 404, 796, 932];
  for (const y of [350, 512]) {
    for (const x of canopyXs) {
      canopies.push(
        <g key={`${x}-${y}`} opacity={0.9}>
          <polygon points={star(x, y, 34, 30, 8)} fill="none" stroke="var(--map-line)" strokeWidth={1.2} />
          <polygon points={star(x, y, 30, 12, 8, Math.PI / 8)} fill="none" stroke="var(--map-detail)" strokeWidth={0.8} />
          <circle cx={x} cy={y} r={2.5} fill="var(--map-line)" />
        </g>,
      );
    }
  }

  return (
    <g aria-hidden="true">
      <defs>
        <pattern id="aman-girih" width="48" height="48" patternUnits="userSpaceOnUse">
          <polygon points={star(24, 24, 15, 10.5, 8)} fill="none" stroke="var(--map-pattern)" strokeWidth={0.8} />
          <rect x={18} y={18} width={12} height={12} transform="rotate(45 24 24)" fill="none" stroke="var(--map-pattern)" strokeWidth={0.6} />
          <path d="M0 24 L9 24 M39 24 L48 24 M24 0 L24 9 M24 39 L24 48" stroke="var(--map-pattern)" strokeWidth={0.6} />
        </pattern>
        <pattern id="aman-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <line x1="0" y1="0" x2="0" y2="8" stroke="var(--map-detail)" strokeWidth={1} />
        </pattern>
      </defs>

      <rect x={0} y={0} width={MAP_W} height={MAP_H} fill="var(--map-bg)" />

      {/* Precinct boundary */}
      <rect x={60} y={50} width={1080} height={660} fill="var(--map-floor)" stroke="var(--map-line)" strokeWidth={2.5} rx={3} />

      {/* Prayer hall (north) */}
      <rect x={120} y={70} width={960} height={170} fill="none" stroke="var(--map-line)" strokeWidth={1.5} />
      <rect x={560} y={70} width={80} height={22} fill="url(#aman-hatch)" opacity={0.7} />
      {[260, 420, 780, 940].map((x) => (
        <g key={x}>
          <circle cx={x} cy={160} r={20} fill="none" stroke="var(--map-line)" strokeWidth={1} strokeDasharray="3 3" />
          <circle cx={x} cy={160} r={4} fill="var(--map-line)" />
        </g>
      ))}
      <text x={600} y={252} textAnchor="middle" {...label}>
        PRAYER HALL · SCHEMATIC
      </text>

      {/* Courtyard (sahn) with geometric pattern */}
      <rect x={180} y={290} width={840} height={300} fill="var(--map-court)" stroke="var(--map-line)" strokeWidth={1.5} />
      <rect x={180} y={290} width={840} height={300} fill="url(#aman-girih)" opacity={0.16} />
      <rect x={196} y={306} width={808} height={268} fill="none" stroke="var(--map-pattern)" strokeOpacity={0.28} strokeWidth={1} strokeDasharray="1 5" />
      {canopies}
      <text x={600} y={580} textAnchor="middle" {...label} opacity={0.9}>
        OPEN COURTYARD
      </text>

      {/* Arcades */}
      <rect x={96} y={296} width={60} height={308} fill="none" stroke="var(--map-detail)" strokeWidth={1} />
      <rect x={1044} y={296} width={60} height={308} fill="none" stroke="var(--map-detail)" strokeWidth={1} />
      <text x={126} y={287} textAnchor="middle" {...label} fontSize={9.5}>
        ARCADE
      </text>
      <text x={1074} y={287} textAnchor="middle" {...label} fontSize={9.5}>
        ARCADE
      </text>
      {columns}

      {/* Walkways from gates */}
      <g stroke="var(--map-line)" strokeWidth={1.2} strokeDasharray="6 6" fill="none" opacity={0.9}>
        <path d="M60 430 L180 430" />
        <path d="M1140 430 L1020 430" />
        <path d="M300 710 L300 590" />
        <path d="M600 710 L600 590" />
        <path d="M900 710 L900 590" />
        <path d="M600 240 L600 290" />
      </g>

      {/* Minarets */}
      {[
        [82, 72],
        [1118, 72],
        [82, 688],
        [1118, 688],
      ].map(([x, y]) => (
        <g key={`${x}${y}`}>
          <polygon points={octagon(x, y, 13)} fill="var(--map-floor)" stroke="var(--map-line)" strokeWidth={1.5} />
          <polygon points={octagon(x, y, 6)} fill="none" stroke="var(--map-pattern)" strokeOpacity={0.6} strokeWidth={1} />
        </g>
      ))}

      {/* Gates */}
      <Gate x={60} y={430} side="left" name="GATE 1" />
      <Gate x={1140} y={430} side="right" name="GATE 2" />
      <Gate x={300} y={710} side="bottom" name="GATE 3" />
      <Gate x={600} y={710} side="bottom" name="GATE 4" />
      <Gate x={900} y={710} side="bottom" name="GATE 5" />

      {/* Compass */}
      <g transform="translate(1160 740)" opacity={0.75}>
        <path d="M0 -14 L4 0 L0 -3 L-4 0 Z" fill="var(--map-pattern)" />
        <text x={0} y={-17} textAnchor="middle" {...label} fontSize={9}>
          N
        </text>
      </g>
    </g>
  );
}

export const FloorPlan = memo(FloorPlanImpl);
