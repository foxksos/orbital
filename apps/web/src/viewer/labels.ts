import type { Camera, Vector3 } from "three";
import { EARTH_RADIUS_SCENE } from "./Earth";
import { type Box, segmentHitsSphere } from "./geometry";

/**
 * Move an HTML label over a scene point, or hide it when the point is behind
 * the camera or behind the Earth. ``local`` is relative to the Earth's center;
 * ``origin`` is where the Earth's center is drawn (floating origin). Returns
 * the point on screen (CSS pixels), or null when hidden.
 */
export function placeLabel(
  el: HTMLElement,
  local: Vector3 | undefined,
  origin: Vector3,
  camera: Camera & { position: Vector3 },
  size: { width: number; height: number },
  scratch: Vector3,
): { x: number; y: number } | null {
  if (!local) {
    el.style.visibility = "hidden";
    return null;
  }
  const at = scratch.copy(local).add(origin);
  const hidden = segmentHitsSphere(camera.position, at, origin, EARTH_RADIUS_SCENE * 0.995);
  at.project(camera);
  if (hidden || at.z > 1) {
    el.style.visibility = "hidden";
    return null;
  }
  const x = (at.x * 0.5 + 0.5) * size.width;
  const y = (-at.y * 0.5 + 0.5) * size.height;
  el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
  el.style.visibility = "visible";
  return { x, y };
}

/** Where a label placed at a screen point sits (its CSS offset: 10 px right, 10 px up). */
export function labelBox(el: HTMLElement, at: { x: number; y: number }): Box {
  return { x: at.x + 10, y: at.y - 10, w: el.offsetWidth, h: el.offsetHeight };
}
