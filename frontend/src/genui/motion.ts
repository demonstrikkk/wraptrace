import type { Transition, Variants } from "framer-motion";
import { useReducedMotion } from "framer-motion";

/**
 * Motion is part of the interface's grammar, so the values live in one place
 * instead of being retyped per component.
 *
 * Two rules keep it from becoming decoration:
 *
 * 1. Every animation communicates a real state change (a message arrived, a
 *    tool started, a card settled). Nothing loops for atmosphere.
 * 2. Every preset has a reduced-motion twin that collapses transforms to
 *    opacity only. The global CSS rule cannot reach framer-motion's Web
 *    Animations API output, so this must be handled in JS.
 */

export const springSnappy: Transition = {
  type: "spring",
  stiffness: 480,
  damping: 36,
  mass: 0.8,
};

export const springSettle: Transition = {
  type: "spring",
  stiffness: 260,
  damping: 30,
  mass: 1,
};

export const fadeFast: Transition = { duration: 0.14, ease: [0.2, 0.8, 0.2, 1] };

const messageHidden: Variants = {
  hidden: { opacity: 0, y: 10 },
  visible: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -6 },
};

const messageHiddenReduced: Variants = {
  hidden: { opacity: 0 },
  visible: { opacity: 1 },
  exit: { opacity: 0 },
};

const cardHidden: Variants = {
  hidden: { opacity: 0, y: 8, scale: 0.994 },
  visible: { opacity: 1, y: 0, scale: 1 },
  exit: { opacity: 0, scale: 0.996 },
};

const cardHiddenReduced: Variants = {
  hidden: { opacity: 0 },
  visible: { opacity: 1 },
  exit: { opacity: 0 },
};

const rowHidden: Variants = {
  hidden: { opacity: 0, x: -4 },
  visible: { opacity: 1, x: 0 },
};

const rowHiddenReduced: Variants = {
  hidden: { opacity: 0 },
  visible: { opacity: 1 },
};

export interface GenUIMotion {
  reduced: boolean;
  message: Variants;
  card: Variants;
  row: Variants;
  messageTransition: Transition;
  cardTransition: Transition;
  rowTransition: Transition;
}

/**
 * Motion presets bound to the user's reduced-motion preference.
 *
 * When reduced motion is requested the variants keep their *names* (so
 * `initial`/`animate`/`exit` stay valid) but animate opacity only, and the
 * transitions collapse to a short fade.
 */
export function useGenUIMotion(): GenUIMotion {
  const reduced = useReducedMotion() ?? false;
  if (reduced) {
    return {
      reduced,
      message: messageHiddenReduced,
      card: cardHiddenReduced,
      row: rowHiddenReduced,
      messageTransition: fadeFast,
      cardTransition: fadeFast,
      rowTransition: fadeFast,
    };
  }
  return {
    reduced,
    message: messageHidden,
    card: cardHidden,
    row: rowHidden,
    messageTransition: springSettle,
    cardTransition: springSnappy,
    rowTransition: springSettle,
  };
}
