.pragma library

const COORDINATE_RE = /^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$/

// "lat, lon" text as [lat, lon], or null for an address.
function parseCoordinate(text) {
    const m = COORDINATE_RE.exec(text || "")
    if (!m)
        return null
    const lat = parseFloat(m[1])
    const lon = parseFloat(m[2])
    return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? [lat, lon] : null
}