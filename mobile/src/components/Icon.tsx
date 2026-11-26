// DewBetter's line icons, drawn on a 24-point grid with a 1.7 stroke, copied from the design
// canvas. Decorative by default: screen readers skip them, and the text beside them carries
// the meaning.

import Svg, { Circle, Path, Rect } from 'react-native-svg';

import { colors } from '../theme';

type Shape =
  | { path: string; dash?: string; filled?: boolean; width?: number }
  | { circle: [cx: number, cy: number, r: number]; dash?: string }
  | { rect: [x: number, y: number, w: number, h: number, r: number] };

const DROP = 'M12 3c3.5 4.2 6 7.5 6 10.5a6 6 0 0 1-12 0C6 10.5 8.5 7.2 12 3z';

const ICONS = {
  // Flag levels, clashes and reading states
  avoid: [{ circle: [12, 12, 8.5] }, { path: 'M6 6l12 12' }],
  caution: [{ path: 'M12 4.2l8.3 14.8H3.7z' }, { path: 'M12 10v4.2M12 16.6v.2' }],
  know: [{ path: DROP }, { path: 'M12 12.5v3.5M12 9.8v.1' }],
  clash: [{ circle: [6, 12, 3.5] }, { circle: [18, 12, 3.5] }, { path: 'M12 5v14' }],
  clashTime: [{ circle: [12, 12, 8.5] }, { path: 'M12 7.5V12l3 2' }, { path: 'M4 20L20 4' }],
  check: [{ path: 'M5 12.5l4.5 4.5L19 7.5' }],
  guess: [
    { circle: [12, 12, 8.5], dash: '3 2.4' },
    { path: 'M9.7 9.6a2.4 2.4 0 1 1 3.3 2.2c-.7.3-1 .8-1 1.5v.3M12 16.6v.2' },
  ],
  unknown: [{ circle: [12, 12, 8.5], dash: '1 3' }, { path: 'M8.5 12h7' }],
  // Time of day
  sun: [
    { circle: [12, 12, 4] },
    { path: 'M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6L7 7M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4' },
  ],
  moon: [{ path: 'M19 14.5A7.5 7.5 0 1 1 9.5 5a6 6 0 0 0 9.5 9.5z' }],
  both: [{ circle: [12, 12, 8] }, { path: 'M12 4a8 8 0 0 0 0 16z', filled: true }],
  either: [{ circle: [12, 12, 8.5] }, { path: 'M12 7.5V12l3 2' }],
  // Navigation
  home: [{ path: 'M4 11l8-6.5 8 6.5V20H4z' }, { path: 'M10 20v-5h4v5' }],
  shelf: [
    { rect: [5, 9, 4, 11, 1.5] },
    { rect: [10, 5, 4, 15, 1.5] },
    { path: 'M15.5 20l2.2-10 2.8.6-2.2 9.4M3 20h18' },
  ],
  routine: [{ path: 'M4 7h11M4 12h16M4 17h9' }, { circle: [18.5, 7, 1.5] }, { circle: [15.5, 17, 1.5] }],
  me: [{ circle: [12, 9, 3.6] }, { path: 'M5 20c1.3-3.6 4-5 7-5s5.7 1.4 7 5' }],
  scan: [{ path: 'M4 9V5h4M16 5h4v4M20 15v4h-4M8 19H4v-4M8 10h8M8 14h5' }],
  calendar: [{ rect: [4, 5.5, 16, 14.5, 3] }, { path: 'M4 10h16M8.5 3.5v4M15.5 3.5v4' }],
  // Actions
  back: [{ path: 'M14.5 6l-6 6 6 6' }],
  close: [{ path: 'M7 7l10 10M17 7L7 17' }],
  plus: [{ path: 'M12 5v14M5 12h14' }],
  chevron: [{ path: 'M9.5 6l6 6-6 6' }],
  down: [{ path: 'M6 9.5l6 6 6-6' }],
  up: [{ path: 'M6 14.5l6-6 6 6' }],
  edit: [{ path: 'M5 19l1-4 9.5-9.5 3 3L9 18z' }],
  trash: [{ path: 'M5 7h14M9 7V5h6v2M7 7l1 13h8l1-13' }],
  camera: [{ path: 'M4 8.5h3l1.5-2h7l1.5 2h3v10H4z' }, { circle: [12, 13, 3.5] }],
  photo: [
    { rect: [4, 5, 16, 14, 3] },
    { circle: [9, 10, 1.6] },
    { path: 'M5 17l4.5-4.5 3 3 2-2L19 17' },
  ],
  type: [{ path: 'M5 7V5h14v2M12 5v14M9 19h6' }],
  eye: [
    { path: 'M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z' },
    { circle: [12, 12, 3] },
  ],
  signOut: [{ path: 'M10 5H5v14h5M14 8l4 4-4 4M18 12H9' }],
  pause: [{ path: 'M9 6v12M15 6v12' }],
  refresh: [{ path: 'M19 8a7.5 7.5 0 1 0 1 6M19 4v4h-4' }],
  // Things and states
  drop: [{ path: DROP }],
  dropAge: [{ path: DROP }, { path: 'M6.3 14h11.4' }],
  info: [{ circle: [12, 12, 8.5] }, { path: 'M12 11v5M12 7.8v.2' }],
  wifiOff: [
    {
      path: 'M3 9a14 14 0 0 1 4-2.5M10.5 5.6A14 14 0 0 1 21 9M6 12.5a9 9 0 0 1 3-1.8M14.5 11a9 9 0 0 1 3.5 1.5M9.3 16a4.5 4.5 0 0 1 5.4 0M12 19.5v.1M4 4l16 16',
    },
  ],
  cloud: [{ path: 'M6.5 18a4 4 0 0 1-.4-8 6 6 0 0 1 11.6 1.5A3.3 3.3 0 0 1 17.5 18z' }, { path: 'M12 11v3M12 16v.1' }],
  search: [{ circle: [11, 11, 6.5] }, { path: 'M16 16l4 4' }],
  spark: [{ path: 'M12 4c.6 3.8 2.2 5.4 6 6-3.8.6-5.4 2.2-6 6-.6-3.8-2.2-5.4-6-6 3.8-.6 5.4-2.2 6-6z' }],
  frame: [{ path: 'M4 9V5h4M16 5h4v4M20 15v4h-4M8 19H4v-4M8 10h8M8 14h5' }],
  focus: [{ circle: [12, 12, 3] }, { path: 'M12 3v3M12 18v3M3 12h3M18 12h3' }],
  bulb: [{ path: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z' }],
  lock: [{ rect: [5.5, 10.5, 13, 9.5, 2.5] }, { path: 'M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5' }],
} satisfies Record<string, Shape[]>;

export type IconName = keyof typeof ICONS;

type IconProps = { name: IconName; size?: number; color?: string; strokeWidth?: number };

export default function Icon({ name, size = 20, color = colors.text, strokeWidth = 1.7 }: IconProps) {
  const shapes: Shape[] = ICONS[name];
  const stroke = { stroke: color, strokeWidth, strokeLinecap: 'round', strokeLinejoin: 'round' } as const;
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" accessible={false}>
      {shapes.map((shape, index) => {
        if ('circle' in shape) {
          const [cx, cy, r] = shape.circle;
          return <Circle key={index} cx={cx} cy={cy} r={r} strokeDasharray={shape.dash} {...stroke} />;
        }
        if ('rect' in shape) {
          const [x, y, width, height, r] = shape.rect;
          return <Rect key={index} x={x} y={y} width={width} height={height} rx={r} {...stroke} />;
        }
        return shape.filled ? (
          <Path key={index} d={shape.path} fill={color} />
        ) : (
          <Path key={index} d={shape.path} strokeDasharray={shape.dash} {...stroke} />
        );
      })}
    </Svg>
  );
}
