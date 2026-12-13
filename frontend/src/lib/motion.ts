const visible = { opacity: 1, transform: "translateY(0px)" };

export const EASE_IN = "cubic-bezier(0.55, 0.055, 0.675, 0.19)";
export const EASE_OUT = "cubic-bezier(0.215, 0.61, 0.355, 1)";

/** True when the user has asked the OS to minimise motion. */
export function prefersReducedMotion(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Fade out, swap the content, then enter from the opposite direction. Returns a cancel function. */
export function animateStepSwap(
  element: HTMLElement,
  exitY: number,
  exitDuration: number,
  enterDuration: number,
  swap: () => void,
): () => void {
  const hidden = (y: number) => ({ opacity: 0, transform: `translateY(${y}px)` });
  const exit = element.animate([visible, hidden(exitY)], {
    duration: exitDuration,
    easing: EASE_IN,
    fill: "forwards",
  });
  let entrance: Animation | undefined;
  exit.onfinish = () => {
    exit.cancel();
    swap();
    if (!prefersReducedMotion()) {
      entrance = element.animate([hidden(-exitY), visible], {
        duration: enterDuration,
        easing: EASE_OUT,
      });
    }
  };

  return () => {
    exit.onfinish = null;
    exit.cancel();
    entrance?.cancel();
  };
}
