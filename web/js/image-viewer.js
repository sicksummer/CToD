import { h } from "./util.js";
import { pushEsc, popEsc, openPopover, showToast } from "./dialog.js";
import { t } from "./i18n.js";

let activeViewer = null;

async function fetchImageBlob(url) {
  const response = await fetch(url, { credentials: "same-origin" });
  if (!response.ok) throw new Error("image fetch failed");
  return response.blob();
}

function blobToDataUrl(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error || new Error("read failed"));
    reader.readAsDataURL(blob);
  });
}

async function toPngBlob(blob) {
  if (blob.type === "image/png") return blob;
  const objectUrl = URL.createObjectURL(blob);
  try {
    const image = await new Promise((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("image decode failed"));
      el.src = objectUrl;
    });
    const canvas = document.createElement("canvas");
    canvas.width = image.naturalWidth || image.width;
    canvas.height = image.naturalHeight || image.height;
    canvas.getContext("2d").drawImage(image, 0, 0);
    return await new Promise((resolve, reject) => {
      canvas.toBlob(out => out ? resolve(out) : reject(new Error("png conversion failed")), "image/png");
    });
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

// Copies an image as HTML with an embedded data URL. Browsers only allow writing a real bitmap
// to the clipboard from a secure context (HTTPS or localhost); on plain HTTP this keeps the
// image for pasting into CToD's own notes (the paste handler uploads data URLs as images).
function copyImageHtml(dataUrl) {
  const onCopy = event => {
    if (!event.clipboardData) return;
    event.preventDefault();
    event.clipboardData.setData("text/html", `<img src="${dataUrl}" alt="">`);
  };
  document.addEventListener("copy", onCopy, true);
  const area = document.createElement("textarea");
  area.value = " ";
  area.style.position = "fixed";
  area.style.left = "-9999px";
  area.style.top = "0";
  document.body.appendChild(area);
  area.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  area.remove();
  document.removeEventListener("copy", onCopy, true);
  return ok;
}

async function copyViewerImage(url) {
  try {
    const blob = await fetchImageBlob(url);
    if (navigator.clipboard && window.ClipboardItem && window.isSecureContext) {
      try {
        const png = await toPngBlob(blob);
        await navigator.clipboard.write([new ClipboardItem({ "image/png": png })]);
        showToast(t("Image copied"));
        return;
      } catch {
        // fall back to the HTML clipboard below
      }
    }
    const dataUrl = await blobToDataUrl(blob);
    if (copyImageHtml(dataUrl)) showToast(t("Image copied"));
    else showToast(t("Could not copy the image"));
  } catch {
    showToast(t("Could not copy the image"));
  }
}

export function closeImageViewer() {
  if (activeViewer) activeViewer.close();
}

export function showImageViewer(url) {
  if (activeViewer) activeViewer.close();
  const img = h("img", { class: "image-viewer-img", src: url, alt: "", draggable: false });
  const stage = h("div", { class: "image-viewer-stage" }, img);
  const closeButton = h("button", { type: "button", class: "image-viewer-close", text: "✕", "aria-label": "Close" });
  const overlay = h("div", { class: "image-viewer" }, stage, closeButton);
  let menu = null;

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
    if (menu) { menu.close(); menu = null; }
    popEsc(escHandler);
    document.removeEventListener("keydown", onKey);
    overlay.remove();
    activeViewer = null;
  };
  overlay.addEventListener("contextmenu", event => {
    event.preventDefault();
    event.stopPropagation();
    if (menu) menu.close();
    menu = openPopover(null, {
      x: event.clientX,
      y: event.clientY,
      className: "image-viewer-menu",
      onClose: () => { menu = null; },
      items: [{ text: t("Copy"), onClick: () => { copyViewerImage(url); } }],
    });
  });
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
