import { h } from "./util.js";
import { pushEsc, popEsc } from "./dialog.js";

let activeViewer = null;

export function closeImageViewer() {
  if (activeViewer) activeViewer.close();
}

export function showImageViewer(url) {
  if (activeViewer) activeViewer.close();
  const img = h("img", { class: "image-viewer-img", src: url, alt: "", draggable: false });
  const stage = h("div", { class: "image-viewer-stage" }, img);
  const closeButton = h("button", { type: "button", class: "image-viewer-close", text: "✕", "aria-label": "Close" });
  const overlay = h("div", { class: "image-viewer" }, stage, closeButton);

  let scale = 1;
  let tx = 0;
  let ty = 0;
  const apply = () => {
    img.style.transform = `translate(${tx}px, ${ty}px) scale(${scale})`;
  };
  const zoomAt = (newScale, clientX, clientY) => {
    newScale = Math.max(1, Math.min(8, newScale));
    if (newScale === scale) return;
    const rect = stage.getBoundingClientRect();
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;
    const px = (clientX - cx - tx) / scale;
    const py = (clientY - cy - ty) / scale;
    scale = newScale;
    if (scale === 1) {
      tx = 0;
      ty = 0;
    } else {
      tx = clientX - cx - px * scale;
      ty = clientY - cy - py * scale;
    }
    apply();
  };
  const escHandler = () => close();
  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    popEsc(escHandler);
    document.removeEventListener("keydown", onKey);
    overlay.remove();
    activeViewer = null;
  };
  const onKey = event => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close();
    }
  };
  closeButton.addEventListener("click", close);
  overlay.addEventListener("click", event => {
    if (event.target === overlay || event.target === stage) close();
  });
  stage.addEventListener("wheel", event => {
    event.preventDefault();
    zoomAt(scale * Math.pow(1.2, event.deltaY / 120), event.clientX, event.clientY);
  }, { passive: false });
  stage.addEventListener("dblclick", event => {
    zoomAt(scale > 1 ? 1 : 2.5, event.clientX, event.clientY);
  });

  const pointers = new Map();
  let dragStart = null;
  let pinchStart = null;
  stage.addEventListener("pointerdown", event => {
    if (event.button !== undefined && event.button !== 0 && event.pointerType === "mouse") return;
    stage.setPointerCapture(event.pointerId);
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.size === 1 && scale > 1) {
      dragStart = { x: event.clientX, y: event.clientY, tx, ty };
    } else if (pointers.size === 2) {
      const pts = [...pointers.values()];
      pinchStart = {
        distance: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y),
        scale,
        cx: (pts[0].x + pts[1].x) / 2,
        cy: (pts[0].y + pts[1].y) / 2,
      };
      dragStart = null;
    }
  });
  stage.addEventListener("pointermove", event => {
    if (!pointers.has(event.pointerId)) return;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.size === 2 && pinchStart) {
      const pts = [...pointers.values()];
      const distance = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
      if (pinchStart.distance > 0) {
        zoomAt(pinchStart.scale * distance / pinchStart.distance, pinchStart.cx, pinchStart.cy);
      }
    } else if (dragStart && scale > 1) {
      tx = dragStart.tx + (event.clientX - dragStart.x);
      ty = dragStart.ty + (event.clientY - dragStart.y);
      apply();
    }
  });
  const release = event => {
    pointers.delete(event.pointerId);
    if (pointers.size < 2) pinchStart = null;
    if (pointers.size === 0) dragStart = null;
  };
  stage.addEventListener("pointerup", release);
  stage.addEventListener("pointercancel", release);

  document.body.appendChild(overlay);
  pushEsc(escHandler);
  document.addEventListener("keydown", onKey, true);
  activeViewer = { close };
  return activeViewer;
}
