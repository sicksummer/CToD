import { h, iconEl, parseCoordinateText } from "./util.js";
import { t } from "./i18n.js";
import { apiGet } from "./api.js";
import { pushEsc, popEsc } from "./dialog.js";
import { openAmapUrl } from "./maplink.js";
import { wgs84ToGcj02, gcj02ToWgs84, haversineMeters } from "./geo.js";

const TILE_SIZE = 256;
const MIN_ZOOM = 3;
const MAX_ZOOM = 18;
const DEFAULT_CENTER = { lat: 30, lon: 105 };
const TILE_URL = (x, y, z) =>
  `https://webrd0${1 + ((x + y) & 3)}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x=${x}&y=${y}&z=${z}`;

function worldSize(zoom) {
  return TILE_SIZE * Math.pow(2, zoom);
}

function lonToX(lon, zoom) {
  return (lon + 180) / 360 * worldSize(zoom);
}

function latToY(lat, zoom) {
  const sin = Math.sin(lat * Math.PI / 180);
  const clamped = Math.max(-0.9999, Math.min(0.9999, sin));
  return (0.5 - Math.log((1 + clamped) / (1 - clamped)) / (4 * Math.PI)) * worldSize(zoom);
}

function xToLon(x, zoom) {
  return x / worldSize(zoom) * 360 - 180;
}

function yToLat(y, zoom) {
  const n = Math.PI - 2 * Math.PI * y / worldSize(zoom);
  return 180 / Math.PI * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
}

export function openMapPicker({ initialText = "", amapEnabled = false, onPicked, onClose } = {}) {
  let closed = false;
  let center = { ...DEFAULT_CENTER };
  let zoom = 3;
  let address = "";
  let addressCoordinate = null;
  let status = "";
  let locateReason = "";
  let confirmPending = false;
  let locating = false;
  let searchRequest = 0;
  let reverseRequest = 0;
  let lookupTimer = null;
  let lookupTimerRunning = false;
  let searchSeq = 0;
  let reverseSeq = 0;

  const mapTiles = h("div", { class: "map-tiles" });
  const mapLayer = h("div", { class: "map-layer" }, mapTiles);
  const pin = h("div", { class: "map-pin" }, iconEl("place", 40, "#FF3B30"));
  const zoomInButton = h("button", { type: "button", class: "map-round-button", text: "+", "aria-label": "Zoom in" });
  const zoomOutButton = h("button", { type: "button", class: "map-round-button", text: "−", "aria-label": "Zoom out" });
  const locateButton = h("button", { type: "button", class: "map-round-button map-locate", title: t("My location") },
    iconEl("myLocation", 24, "#007AFF"));
  const locateSpinner = h("div", { class: "map-spinner", style: "display:none" });
  locateButton.appendChild(locateSpinner);
  const mapArea = h("div", { class: "map-area" },
    mapLayer, pin,
    h("div", { class: "map-zoom-controls" }, zoomInButton, zoomOutButton),
    locateButton);
  const searchInput = h("input", {
    type: "text", class: "map-search-input", placeholder: t("Search for a place"),
    autocomplete: "off", spellcheck: false, value: initialText || "",
  });
  const searchButton = h("button", { type: "button", class: "map-search-button", text: t("Search") });
  const searchBar = h("div", { class: "map-search-bar" },
    iconEl("search", 20, "#8E8E93"), searchInput, searchButton);
  const cancelButton = h("button", { type: "button", class: "round-button", text: "✕", "aria-label": "Cancel" });
  const confirmButton = h("button", { type: "button", class: "round-button primary", text: "✓", "aria-label": "Confirm" });
  const titleEl = h("div", { class: "overlay-title", text: t("Choose location") });
  const header = h("div", { class: "overlay-header" }, cancelButton, titleEl, confirmButton);
  const statusLabel = h("div", { class: "map-status-text" });
  const openMapsButton = h("button", { type: "button", class: "map-open-button", text: t("Open in Maps") });
  const bottomBar = h("div", { class: "map-bottom-bar" },
    iconEl("place", 22, "#FF3B30"), statusLabel, openMapsButton);
  const overlay = h("div", { class: "overlay-page map-picker" },
    header,
    h("div", { class: "map-search-wrap" }, searchBar),
    mapArea,
    bottomBar);
  document.body.appendChild(overlay);

  const tileMap = new Map();
  let dragState = null;
  const pointers = new Map();
  let pinchState = null;
  let lastTap = 0;
  let movedDuringDrag = false;

  function centerPixels() {
    return { x: lonToX(center.lon, zoom), y: latToY(center.lat, zoom) };
  }

  function clampCenter() {
    center.lat = Math.max(-85, Math.min(85, center.lat));
    let lon = center.lon;
    while (lon > 180) lon -= 360;
    while (lon < -180) lon += 360;
    center.lon = lon;
  }

  function applyLayerTransform() {
    const rect = mapArea.getBoundingClientRect();
    const w = rect.width || 320;
    const hh = rect.height || 400;
    const p = centerPixels();
    mapTiles.style.transform = `translate(${w / 2 - p.x}px, ${hh / 2 - p.y}px)`;
  }

  function ensureTiles() {
    const rect = mapArea.getBoundingClientRect();
    const w = rect.width || 320;
    const hh = rect.height || 400;
    const p = centerPixels();
    const left = p.x - w / 2 - TILE_SIZE;
    const right = p.x + w / 2 + TILE_SIZE;
    const top = p.y - hh / 2 - TILE_SIZE;
    const bottom = p.y + hh / 2 + TILE_SIZE;
    const count = Math.pow(2, zoom);
    const minX = Math.max(0, Math.floor(left / TILE_SIZE));
    const maxX = Math.min(count - 1, Math.floor(right / TILE_SIZE));
    const minY = Math.max(0, Math.floor(top / TILE_SIZE));
    const maxY = Math.min(count - 1, Math.floor(bottom / TILE_SIZE));
    const wanted = new Set();
    for (let x = minX; x <= maxX; x++) {
      for (let y = minY; y <= maxY; y++) {
        const key = `${zoom}/${x}/${y}`;
        wanted.add(key);
        if (tileMap.has(key)) continue;
        const img = h("img", {
          class: "map-tile",
          src: TILE_URL(x, y, zoom),
          alt: "",
          draggable: false,
          style: `left:${x * TILE_SIZE}px;top:${y * TILE_SIZE}px;`,
        });
        img.addEventListener("error", () => img.classList.add("failed"));
        tileMap.set(key, img);
        mapTiles.appendChild(img);
      }
    }
    for (const [key, img] of [...tileMap.entries()]) {
      if (!wanted.has(key)) {
        img.remove();
        tileMap.delete(key);
      }
    }
  }

  function rebuildTiles() {
    for (const img of tileMap.values()) img.remove();
    tileMap.clear();
    ensureTiles();
    applyLayerTransform();
  }

  function renderMap() {
    ensureTiles();
    applyLayerTransform();
    zoomInButton.disabled = zoom >= MAX_ZOOM;
    zoomOutButton.disabled = zoom <= MIN_ZOOM;
    renderStatus();
  }

  function addressAtPin() {
    return address !== "" && isAtCenter(addressCoordinate);
  }

  function isAtCenter(coord) {
    if (!coord) return false;
    return haversineMeters(coord.lat, coord.lon, center.lat, center.lon) < 5;
  }

  function statusText() {
    if (status === "noKey" && !confirmPending && !(lookupTimerRunning || lookupTimer)) {
      return t("Set the AMap key in the ••• menu to search and look up addresses");
    }
    if (status === "noKey") {
      return t("Set the AMap key in the ••• menu to search and look up addresses");
    }
    if (confirmPending || status === "lookingUp" || lookupTimerRunning) {
      return t("Looking up address…");
    }
    if (status === "searching") return t("Searching…");
    if (status === "noResults") return t("No results");
    if (status === "locateFailed") {
      if (locateReason === "disabled") return t("Turn on location services in the system settings, then try again");
      if (locateReason === "permission") return t("CToD is not allowed to use the location; allow it in the system settings");
      if (locateReason === "timeout") return t("No location yet; try again where the sky is visible");
      return t("Could not get the current location");
    }
    if (status === "lookupFailed") return t("Address lookup failed");
    if (addressAtPin()) return address;
    return t("Drag the map to place the pin");
  }

  function renderStatus() {
    statusLabel.textContent = statusText();
    statusLabel.classList.toggle("found", addressAtPin());
    searchButton.disabled = searchInput.value.trim() === "";
    confirmButton.disabled = confirmPending;
    locateButton.disabled = locating;
    locateSpinner.style.display = locating ? "block" : "none";
    const locateIcon = locateButton.querySelector("svg");
    if (locateIcon) locateIcon.style.visibility = locating ? "hidden" : "visible";
  }

  function stopLookupTimer() {
    if (lookupTimer) clearTimeout(lookupTimer);
    lookupTimer = null;
    lookupTimerRunning = false;
  }

  function startLookupTimer() {
    if (lookupTimer) clearTimeout(lookupTimer);
    lookupTimerRunning = true;
    lookupTimer = setTimeout(() => {
      lookupTimer = null;
      lookupTimerRunning = false;
      if (!closed && !isAtCenter(addressCoordinate)) lookUpPin();
    }, 800);
    renderStatus();
  }

  function onCenterChanged() {
    if (closed) return;
    if (isAtCenter(addressCoordinate)) return;
    if (status !== "searching") status = "";
    startLookupTimer();
  }

  function moveTo(lat, lon) {
    center = { lat, lon };
    zoom = 16;
    clampCenter();
    rebuildTiles();
    renderStatus();
  }

  function showFound(label, coord) {
    address = label;
    addressCoordinate = { lat: coord.lat, lon: coord.lon };
    status = "";
    stopLookupTimer();
    moveTo(coord.lat, coord.lon);
  }

  function coordinateText(coord) {
    const [wlat, wlon] = gcj02ToWgs84(coord.lat, coord.lon);
    return `${wlat.toFixed(5)}, ${wlon.toFixed(5)}`;
  }

  function finish(text) {
    confirmPending = false;
    const picked = text;
    close();
    if (onPicked) onPicked(picked);
  }

  function reverseDone(coord, text) {
    const found = Boolean(text);
    address = text || "";
    addressCoordinate = found ? { lat: coord.lat, lon: coord.lon } : null;
    status = found ? "" : "lookupFailed";
    if (confirmPending) finish(found ? text : coordinateText(coord));
    else renderStatus();
  }

  function lookUpPin() {
    stopLookupTimer();
    const coord = { lat: center.lat, lon: center.lon };
    if (!amapEnabled) {
      status = "noKey";
      if (confirmPending) finish(coordinateText(coord));
      else renderStatus();
      return;
    }
    status = "lookingUp";
    const requestId = ++reverseRequest;
    renderStatus();
    apiGet(`/api/v1/amap/regeo?lat=${encodeURIComponent(coord.lat)}&lon=${encodeURIComponent(coord.lon)}`)
      .then(data => {
        if (closed || requestId !== reverseRequest) return;
        reverseDone(coord, (data && data.address) || "");
      })
      .catch(() => {
        if (closed || requestId !== reverseRequest) return;
        reverseDone(coord, "");
      });
  }

  function search(text) {
    text = (text || "").trim();
    if (!text) return;
    if (!amapEnabled) {
      status = "noKey";
      renderStatus();
      return;
    }
    status = "searching";
    stopLookupTimer();
    const requestId = ++searchRequest;
    renderStatus();
    apiGet(`/api/v1/amap/search?q=${encodeURIComponent(text)}`)
      .then(data => {
        if (closed || requestId !== searchRequest) return;
        const result = data && data.status;
        if (result === "ok") {
          showFound(data.label, { lat: data.lat, lon: data.lon });
        } else if (result === "noKey") {
          status = "noKey";
          renderStatus();
        } else {
          status = result === "noResults" ? "noResults" : "lookupFailed";
          renderStatus();
        }
      })
      .catch(() => {
        if (closed || requestId !== searchRequest) return;
        status = "lookupFailed";
        renderStatus();
      });
  }

  function setZoom(newZoom, anchorX, anchorY) {
    newZoom = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, newZoom));
    if (newZoom === zoom) return;
    zoom = newZoom;
    clampCenter();
    rebuildTiles();
    renderStatus();
  }

  function zoomBy(delta) {
    setZoom(zoom + delta);
  }

  function confirm() {
    if (addressAtPin()) {
      finish(address);
      return;
    }
    confirmPending = true;
    renderStatus();
    if (status !== "lookingUp") lookUpPin();
  }

  function openInMaps() {
    const place = searchInput.value.trim() !== "" ? searchInput.value.trim()
      : addressAtPin() ? address : coordinateText(center);
    openAmapUrl("show", place);
  }

  function locate() {
    locating = true;
    status = "";
    stopLookupTimer();
    renderStatus();
    if (!navigator.geolocation) {
      locating = false;
      locateReason = "unknown";
      status = "locateFailed";
      renderStatus();
      return;
    }
    navigator.geolocation.getCurrentPosition(position => {
      if (closed) return;
      locating = false;
      const lat = position.coords.latitude;
      const lon = position.coords.longitude;
      const [glat, glon] = wgs84ToGcj02(lat, lon);
      moveTo(glat, glon);
      status = "";
      renderStatus();
    }, error => {
      if (closed) return;
      locating = false;
      locateReason = error && error.code === 1 ? "permission"
        : error && error.code === 2 ? "disabled"
          : error && error.code === 3 ? "timeout" : "unknown";
      status = "locateFailed";
      renderStatus();
    }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 });
  }

  function pointerPos(event) {
    const rect = mapArea.getBoundingClientRect();
    return { x: event.clientX - rect.left, y: event.clientY - rect.top };
  }

  function onPointerDown(event) {
    if (event.target.closest("button")) return;
    if (event.pointerType === "mouse" && event.button !== 0) return;
    try { mapArea.setPointerCapture(event.pointerId); } catch { /* ignore */ }
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.size === 1) {
      dragState = {
        id: event.pointerId, x: event.clientX, y: event.clientY,
        centerPx: centerPixels(), moved: false,
      };
      pinchState = null;
    } else if (pointers.size === 2) {
      const pts = [...pointers.values()];
      pinchState = {
        distance: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y),
        zoom,
      };
      dragState = null;
    }
  }

  function onPointerMove(event) {
    if (!pointers.has(event.pointerId)) return;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.size === 2 && pinchState) {
      const pts = [...pointers.values()];
      const distance = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
      if (pinchState.distance > 0) {
        const target = Math.round(pinchState.zoom + Math.log2(distance / pinchState.distance));
        if (target !== zoom) setZoom(target);
      }
      return;
    }
    if (!dragState || dragState.id !== event.pointerId) return;
    const dx = event.clientX - dragState.x;
    const dy = event.clientY - dragState.y;
    if (!dragState.moved && Math.hypot(dx, dy) > 4) dragState.moved = true;
    if (!dragState.moved) return;
    movedDuringDrag = true;
    const px = dragState.centerPx.x - dx;
    const py = dragState.centerPx.y - dy;
    const count = worldSize(zoom);
    const clampedY = Math.max(count * 0.001, Math.min(count * 0.999, py));
    center = { lat: yToLat(clampedY, zoom), lon: xToLon(px, zoom) };
    clampCenter();
    ensureTiles();
    applyLayerTransform();
    onCenterChanged();
    event.preventDefault();
  }

  function onPointerEnd(event) {
    if (!pointers.has(event.pointerId)) return;
    pointers.delete(event.pointerId);
    try { mapArea.releasePointerCapture(event.pointerId); } catch { /* ignore */ }
    if (pointers.size < 2) pinchState = null;
    if (pointers.size === 0) {
      const wasTap = dragState && !dragState.moved && event.type === "pointerup";
      dragState = null;
      if (wasTap) {
        const now = Date.now();
        if (now - lastTap < 320) {
          lastTap = 0;
          zoomBy(1);
        } else {
          lastTap = now;
        }
      }
      if (movedDuringDrag) {
        movedDuringDrag = false;
        if (!isAtCenter(addressCoordinate)) startLookupTimer();
      }
    }
  }

  mapArea.addEventListener("pointerdown", onPointerDown);
  mapArea.addEventListener("pointermove", onPointerMove);
  mapArea.addEventListener("pointerup", onPointerEnd);
  mapArea.addEventListener("pointercancel", onPointerEnd);
  mapArea.addEventListener("dblclick", event => {
    if (event.target.closest("button")) return;
    event.preventDefault();
    zoomBy(1);
  });
  mapArea.addEventListener("wheel", event => {
    event.preventDefault();
    if (event.deltaY < 0) zoomBy(1);
    else if (event.deltaY > 0) zoomBy(-1);
  }, { passive: false });

  zoomInButton.addEventListener("click", () => zoomBy(1));
  zoomOutButton.addEventListener("click", () => zoomBy(-1));
  locateButton.addEventListener("click", locate);
  confirmButton.addEventListener("click", confirm);
  cancelButton.addEventListener("click", () => close());
  openMapsButton.addEventListener("click", openInMaps);
  searchInput.addEventListener("input", renderStatus);
  searchInput.addEventListener("keydown", event => {
    if (event.key === "Enter") {
      event.preventDefault();
      search(searchInput.value);
    }
  });
  searchButton.addEventListener("click", () => {
    searchInput.blur();
    search(searchInput.value);
  });
  mapArea.addEventListener("pointerdown", () => {
    // A drag cancels pending lookup; the timer restarts when the drag ends.
  });

  const escHandler = () => close();
  pushEsc(escHandler);

  function close() {
    if (closed) return;
    closed = true;
    stopLookupTimer();
    popEsc(escHandler);
    overlay.remove();
    window.removeEventListener("resize", onResize);
    if (onClose) onClose();
  }

  function onResize() {
    if (!closed) renderMap();
  }
  window.addEventListener("resize", onResize);

  function openWith(text) {
    text = (text || "").trim();
    searchInput.value = text;
    address = "";
    addressCoordinate = null;
    status = "";
    confirmPending = false;
    locating = false;
    locateReason = "";
    renderMap();
    const coordinate = parseCoordinateText(text);
    if (coordinate) {
      const [glat, glon] = wgs84ToGcj02(coordinate[0], coordinate[1]);
      moveTo(glat, glon);
      lookUpPin();
    } else if (text !== "") {
      search(text);
    }
  }

  renderStatus();
  openWith(initialText);

  return { close };
}
