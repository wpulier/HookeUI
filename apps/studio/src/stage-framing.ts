// A moving or clipped eyepiece can produce a new circle on every frame. Only an
// explicit camera choice should let those estimates drive the live viewport.
export function stageFraming(view: { wholeFrame: boolean }, button: HTMLButtonElement, hint: (text: string) => void) {
  const keys = { live: 'live-framing', asset: 'whole-frame' };
  const whole = { live: true, asset: false };
  try {
    whole.live = localStorage.getItem(keys.live) !== 'eyepiece';
    whole.asset = localStorage.getItem(keys.asset) === '1';
  } catch { /* Settings remain usable for this window. */ }

  let source: keyof typeof whole = 'live';
  function apply() {
    view.wholeFrame = whole[source];
    button.setAttribute('aria-pressed', String(view.wholeFrame));
    button.title = view.wholeFrame ? 'Showing the full frame. Click to fit the detected eyepiece.'
      : 'Fitting the detected eyepiece. Click to keep the full frame steady.';
  }
  apply();
  button.addEventListener('click', () => {
    whole[source] = !whole[source];
    apply();
    try {
      localStorage.setItem(keys[source], source === 'live'
        ? (whole.live ? 'full' : 'eyepiece') : (whole.asset ? '1' : ''));
    } catch { /* In-memory choice still applies. */ }
    hint(view.wholeFrame ? 'Showing the full frame.' : 'Auto-fit is on when an eyepiece is detected.');
  });

  return {
    show(next: keyof typeof whole) {
      if (next === source) return;
      source = next;
      apply();
    },
    restoreAsset(value: boolean) {
      whole.asset = value;
      if (source === 'asset') apply();
    },
  };
}
