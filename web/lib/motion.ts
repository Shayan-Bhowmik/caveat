import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";

gsap.registerPlugin(ScrollTrigger);
gsap.defaults({ ease: "expo.out" });

export { gsap, ScrollTrigger };

export const clamp = (low: number, high: number, x: number) => Math.min(high, Math.max(low, x));
export const isCalm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
export const isPhone = () => innerWidth <= 860;

/** Runs once, when the element comes into view. */
export const whenSeen = (trigger: Element, onEnter: () => void) =>
  ScrollTrigger.create({ trigger, start: "top 72%", once: true, onEnter });

let lenis: Lenis | null = null;

export function startSmoothScroll(): () => void {
  if (isCalm()) return () => {};
  const mine = new Lenis({ lerp: 0.11 });
  const tick = (time: number) => mine.raf(time * 1000);
  mine.on("scroll", ScrollTrigger.update);
  gsap.ticker.add(tick);
  gsap.ticker.lagSmoothing(0);
  lenis = mine;
  return () => {
    gsap.ticker.remove(tick);
    mine.destroy();
    lenis = null;
  };
}

/** Forgets leftover momentum, so a new page doesn't keep scrolling. */
export function resetScroll() {
  lenis?.stop();
  lenis?.start();
}

export function scrollToY(y: number) {
  if (lenis) lenis.scrollTo(y);
  else scrollTo(0, y);
}
