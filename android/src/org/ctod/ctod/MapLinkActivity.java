package org.ctod.ctod;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.util.Log;

import java.util.Locale;

/**
 * Opens the AMap app through its URI API, falling back to AMap's web page.
 *
 * Qt can only hand a URL to the system ({@code QDesktopServices.openUrl}), which on Android means
 * the browser, so the https://uri.amap.com links used on the desktop end up in the browser here.
 * The app's own scheme cannot be sent from Qt either: QUrl lowercases the host, and the endpoints
 * are camelCase ({@code viewMap}, {@code keywordNavi}).
 *
 * Python therefore starts this activity with a {@code ctod-map://} URI; the parameters are used to
 * build the AMap intent here, where the case and the package name are ours to keep.
 *
 * Exported so that the {@code ctod-map://} link can start it, hence the strict validation of the
 * parameters: nothing but an AMap intent or AMap's web page can be opened from here.
 */
public class MapLinkActivity extends Activity {

    private static final String TAG = "CToD";
    private static final String AMAP_PACKAGE = "com.autonavi.minimap";
    private static final String SOURCE = "CToD";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        try {
            open(getIntent().getData());
        } catch (Exception e) {
            Log.w(TAG, "cannot open the map: " + e);
        }
        finish();
    }

    private void open(Uri data) {
        if (data == null) {
            return;
        }
        String kind = data.getHost();
        String appUri;
        String webUrl;
        if ("navigate".equals(kind)) {
            Double lat = number(data, "lat");
            Double lon = number(data, "lon");
            if (lat == null || lon == null) {
                return;
            }
            String name = encode(data.getQueryParameter("name"));
            appUri = "androidamap://route/plan/?sourceApplication=" + SOURCE
                    + "&dlat=" + lat + "&dlon=" + lon + "&dname=" + name + "&dev=0&t=0";
            webUrl = "https://uri.amap.com/navigation?to=" + lon + "," + lat
                    + (name.isEmpty() ? "" : "," + name) + "&mode=car&src=" + SOURCE
                    + "&callnative=1";
        } else if ("show".equals(kind)) {
            Double lat = number(data, "lat");
            Double lon = number(data, "lon");
            if (lat == null || lon == null) {
                return;
            }
            String name = encode(data.getQueryParameter("name"));
            appUri = "androidamap://viewMap?sourceApplication=" + SOURCE
                    + "&poiname=" + name + "&lat=" + lat + "&lon=" + lon + "&dev=0";
            webUrl = "https://uri.amap.com/marker?position=" + lon + "," + lat
                    + (name.isEmpty() ? "" : "," + name) + "&coordinate=gcj02&src=" + SOURCE
                    + "&callnative=1";
        } else if ("search".equals(kind)) {
            String keyword = encode(data.getQueryParameter("keyword"));
            if (keyword.isEmpty()) {
                return;
            }
            appUri = "androidamap://keywordNavi?sourceApplication=" + SOURCE
                    + "&keyword=" + keyword + "&style=2";
            webUrl = "https://uri.amap.com/search?keyword=" + keyword + "&src=" + SOURCE
                    + "&callnative=1";
        } else {
            return;
        }

        Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(appUri));
        intent.setPackage(AMAP_PACKAGE);
        try {
            startActivity(intent);
        } catch (ActivityNotFoundException e) {
            Log.i(TAG, "AMap is not installed; opening its web page");
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(webUrl)));
        }
    }

    /** A coordinate from the link; null when it is missing or not a number. */
    private static Double number(Uri data, String key) {
        String text = data.getQueryParameter(key);
        if (text == null) {
            return null;
        }
        try {
            double value = Double.parseDouble(text);
            return Double.isFinite(value)
                    ? Double.valueOf(String.format(Locale.US, "%.6f", value)) : null;
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private static String encode(String text) {
        return text == null ? "" : Uri.encode(text.trim());
    }
}
