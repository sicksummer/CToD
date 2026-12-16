import { apiGet } from "./api.js";
import { showToast } from "./dialog.js";
import { t } from "./i18n.js";

export async function openAmapUrl(kind, place) {
  let pending = null;
  try {
    pending = window.open("", "_blank");
  } catch {
    pending = null;
  }
  try {
    const data = await apiGet(`/api/v1/amap/url?kind=${encodeURIComponent(kind)}&place=${encodeURIComponent(place || "")}`);
    const url = data && data.url;
    if (!url) {
      if (pending) pending.close();
      return;
    }
    if (pending) pending.location.href = url;
    else window.open(url, "_blank", "noopener");
  } catch (err) {
    if (pending) pending.close();
    showToast(t("Could not open the map"));
  }
}
