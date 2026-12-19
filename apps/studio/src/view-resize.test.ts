// The picture follows its box: when the canvas changes size (a side panel opening or closing moves the Stage's edge,
// frame by frame during the motion), the frame is placed at once for the new size, never eased from where the old size
// put it (b041: a 325 px jump, cut off by the Stage's edge for about 30 frames, then a drift back). The glide written for
// the whole frame and eyepiece switch stays.
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { View, placeFrame } from './view';
import { stageFraming } from './stage-framing';
import type { Frame, FrameHeader } from './protocol';

const noop: unknown = new Proxy(function () {}, { get: () => noop, apply: () => noop });
let size = { width: 1008, height: 736 };
let now = 0;
const canvas = {
  width: 0, height: 0,
  getContext: () => noop,
  getBoundingClientRect: () => ({ left: 0, top: 0, ...size, right: size.width, bottom: size.height }),
};
beforeEach(() => {
  size = { width: 1008, height: 736 }; now = 0; canvas.width = 0; canvas.height = 0;
  vi.stubGlobal('matchMedia', () => ({ matches: false })); // motion on
  vi.stubGlobal('window', { devicePixelRatio: 1 });
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  vi.stubGlobal('requestAnimationFrame', () => 0);
  vi.stubGlobal('performance', { now: () => now });
});
afterEach(() => vi.unstubAllGlobals());

type Inner = { resize(): void; draw(): void; placement: { scale: number; ox: number; oy: number } };
const header = { type: 'frame', id: 1, w: 1600, h: 900, dx: 0, dy: 0, fov: [800, 450, 420] } as unknown as FrameHeader;
const frame = (): Frame => ({ header, bitmap: { close() {} } as unknown as ImageBitmap });
const target = (width: number, height: number, whole = false) => placeFrame(header, width, height, 0, whole, 0);
const settled = (view: View) => { const inner = view as unknown as Inner; for (let i = 0; i < 200; i++) { now += 16; inner.draw(); } };

test('after the canvas changes size the picture is placed at once for the new size, insets too', () => {
  const view = new View(canvas as unknown as HTMLCanvasElement);
  const inner = view as unknown as Inner;
  view.setFrame(frame()); settled(view);
  expect(inner.placement.scale).toBeCloseTo(target(1008, 736).scale, 5);
  // The left column opens: the Stage narrows by 340 px. The ResizeObserver's resize draws at once, placed for 668 px.
  size = { width: 668, height: 736 }; now += 16; inner.resize();
  const p = inner.placement, t = target(668, 736);
  expect(p.scale).toBeCloseTo(t.scale, 5); expect(p.ox).toBeCloseTo(t.ox, 3); expect(p.oy).toBeCloseTo(t.oy, 3);
  // The next frame's own draw keeps it there (no glide resumes from the old size).
  now += 16; inner.draw();
  expect(inner.placement.ox).toBeCloseTo(t.ox, 3);
  // During the motion each frame's new size is placed at once too.
  for (const width of [700, 760, 840, 920, 1008]) {
    size = { width, height: 736 }; now += 16; inner.resize();
    expect(inner.placement.ox).toBeCloseTo(target(width, 736).ox, 3);
    expect(inner.placement.scale).toBeCloseTo(target(width, 736).scale, 5);
  }
});

test('the whole frame and eyepiece switch still glides', () => {
  const view = new View(canvas as unknown as HTMLCanvasElement);
  const inner = view as unknown as Inner;
  view.setFrame(frame()); settled(view);
  const eyepiece = target(1008, 736), whole = target(1008, 736, true);
  expect(eyepiece.scale).not.toBeCloseTo(whole.scale, 3);
  view.wholeFrame = true; now += 16; inner.draw();
  const between = inner.placement.scale;
  expect(Math.abs(between - eyepiece.scale)).toBeGreaterThan(1e-4);
  expect(Math.abs(between - whole.scale)).toBeGreaterThan(1e-4);
  settled(view);
  expect(inner.placement.scale).toBeCloseTo(whole.scale, 5);
});

test('the same size again changes nothing: no snap, a glide in progress goes on', () => {
  const view = new View(canvas as unknown as HTMLCanvasElement);
  const inner = view as unknown as Inner;
  view.setFrame(frame()); settled(view);
  view.wholeFrame = true; now += 16; inner.draw();
  const between = inner.placement.scale;
  now += 16; inner.resize(); // same size: the observer can fire without a change
  expect(inner.placement.scale).toBe(between);
  now += 16; inner.draw();
  expect(Math.abs(inner.placement.scale - target(1008, 736, true).scale)).toBeGreaterThan(1e-4);
});

function control(view: View) {
  let click!: () => void;
  let pressed = '';
  const button = {
    addEventListener: (_: string, handler: () => void) => { click = handler; },
    setAttribute: (key: string, value: string) => { if (key === 'aria-pressed') pressed = value; },
  };
  const framing = stageFraming(view, button as unknown as HTMLButtonElement, vi.fn());
  return { ...framing, click, pressed: () => pressed };
}

test('the live view holds the entire camera frame and pointer position as the inferred disc comes and goes', () => {
  const view = new View(canvas as unknown as HTMLCanvasElement);
  const inner = view as unknown as Inner;
  const framing = control(view);
  expect(framing.pressed()).toBe('true');
  const discs: FrameHeader['fov'][] = [null, [98, 183, 1145], [618, 300, 626], [489, 328, 779], [640, 360, 312]];
  const scale = size.width / 1280;
  const top = (size.height - 720 * scale) / 2;
  for (let i = 0; i < 120; ++i) {
    const fov = discs[i % discs.length];
    view.setFrame({ ...frame(), header: { ...header, id: i, w: 1280, h: 720, fov } });
    now += 16; inner.draw();
    expect(inner.placement).toMatchObject({ ox: 0, oy: top, scale });
    expect(view.toFrame(40 * scale, top + 50 * scale)).toEqual([40, 50]);
    expect(view.toFrame(200, top - 1)).toBeNull();
    expect(view.header?.fov).toEqual(fov);
  }
});

test('a saved image or an old preference cannot reframe the camera, and explicit camera choices survive reload', () => {
  const storage = new Map([['whole-frame', '']]);
  vi.stubGlobal('localStorage', { getItem: storage.get.bind(storage), setItem: storage.set.bind(storage) });
  const view = new View(canvas as unknown as HTMLCanvasElement);
  const framing = control(view);
  expect(view.wholeFrame).toBe(true);
  framing.show('asset');
  expect(framing.pressed()).toBe('false');
  framing.restoreAsset(true);
  expect(framing.pressed()).toBe('true');
  framing.show('live');
  framing.restoreAsset(false);
  expect(view.wholeFrame).toBe(true);
  framing.click();
  expect(framing.pressed()).toBe('false');
  framing.show('asset');
  framing.click();
  framing.show('live');
  expect(view.wholeFrame).toBe(false);
  const reopened = control(view);
  expect(reopened.pressed()).toBe('false');
  reopened.click();
  expect(control(view).pressed()).toBe('true');
});
