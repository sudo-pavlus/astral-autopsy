/**
 * Steps and the playhead (Req 5.2, 5.3, 22.5).
 *
 * - Step changes come from an IntersectionObserver whose root is shrunk to the middle line of
 *   the viewport: a Step is "entered" when its box covers that line, i.e. when its midpoint
 *   region crosses the middle of the viewport.
 * - The playhead does no work while its section is off screen. While on screen, a passive scroll
 *   listener only sets a flag; one requestAnimationFrame reads one getBoundingClientRect.
 * - Native scrolling only: nothing here calls preventDefault, scrollTo or changes scroll speed.
 */

export interface StepHandle {
  /** Index of the active Step, -1 before the first one is entered. */
  readonly active: number;
  disconnect(): void;
}

export function observeSteps(
  steps: readonly HTMLElement[],
  onEnter: (index: number) => void,
  rootMargin = "-50% 0px -50% 0px",
): StepHandle {
  let active = -1;
  for (const s of steps) s.classList.remove("is-active");
  const setActive = (i: number): void => {
    if (i === active) return;
    steps[active]?.classList.remove("is-active");
    active = i;
    steps[i]?.classList.add("is-active");
    onEnter(i);
  };
  const io = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        const i = steps.indexOf(e.target as HTMLElement);
        if (i >= 0) setActive(i);
      }
    },
    { rootMargin, threshold: 0 },
  );
  for (const s of steps) io.observe(s);
  return {
    get active() {
      return active;
    },
    disconnect: () => io.disconnect(),
  };
}

export interface Playhead {
  disconnect(): void;
}

/**
 * Reports scroll progress p in [0, 1] through `section`: 0 when its top reaches the middle of
 * the viewport, 1 when its bottom does. Used by the acts with a playhead (acts 2 and 4).
 */
export function createPlayhead(section: HTMLElement, onProgress: (p: number) => void): Playhead {
  let visible = false;
  let dirty = true;
  let frame = 0;
  let last = -1;

  const tick = (): void => {
    frame = 0;
    if (!visible || !dirty) return;
    dirty = false;
    const r = section.getBoundingClientRect();
    const mid = window.innerHeight / 2;
    const p = r.height > 0 ? Math.min(1, Math.max(0, (mid - r.top) / r.height)) : 0;
    if (p !== last) {
      last = p;
      onProgress(p);
    }
  };
  const schedule = (): void => {
    dirty = true;
    if (visible && frame === 0) frame = requestAnimationFrame(tick);
  };

  const io = new IntersectionObserver((entries) => {
    visible = entries.some((e) => e.isIntersecting);
    if (visible) schedule();
  });
  io.observe(section);
  window.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", schedule, { passive: true });

  return {
    disconnect() {
      io.disconnect();
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      if (frame) cancelAnimationFrame(frame);
    },
  };
}
