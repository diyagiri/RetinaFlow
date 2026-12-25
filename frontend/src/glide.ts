import { flushSync } from "react-dom";

/**
 * Apply a state change and let named elements move to their new place (View Transitions API).
 * Elements opt in with a unique `viewTransitionName`. Without browser support, or with reduced motion, the change is instant.
 */
export function glide(change: () => void) {
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) change();
  else document.startViewTransition(() => flushSync(change));
}
