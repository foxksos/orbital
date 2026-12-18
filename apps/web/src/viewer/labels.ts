import type { Camera, Vector3 } from "three";
import { EARTH_RADIUS_SCENE } from "./Earth";
import { segmentHitsSphere } from "./geometry";

/**
 * Move an HTML label over a scene point, or hide it when the point is behind
 * the camera or behind the Earth. ``local`` is relative to the Earth's center;
 * ``origin`` is where the Earth's center is drawn (floating origin).
 */
export function placeLabel(
  el: HTMLElement,
  local: Vector3 | undefined,
  origin: Vector3,
  camera: Camera & { position: Vector3 },
  size: { width: number; height: number },
  scratch: Vector3,
): void {
  if (!local) {
    el.style.visibility = "hidden";
    return;
  }
  const at = scratch.copy(local).add(origin);
  const hidden = segmentHitsSphere(camera.position, at, origin, EARTH_RADIUS_SCENE * 0.995);
  at.project(camera);
  if (hidden || at.z > 1) {
    el.style.visibility = "hidden";
    return;
  }
  const x = (at.x * 0.5 + 0.5) * size.width;
  const y = (-at.y * 0.5 + 0.5) * size.height;
  el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
  el.style.visibility = "visible";
}
