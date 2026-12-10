package org.ctod.ctod;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.util.Log;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.UUID;

/**
 * Picks images with the system document picker and copies them into the app's picked/ folder.
 *
 * Qt's own FileDialog cannot be used on Android here: on MIUI/HyperOS the picked file never comes
 * back to the Qt activity (the activity result is lost: the framework crashes in
 * deliverResultsIfNeeded while delivering it). This activity starts the picker itself, so the
 * result arrives here, copies the images into the app's private files and writes a ready.txt
 * marker; the Python side watches that folder (ctod/platform/android/picker.py) and inserts the images into the
 * notes. Fewer moving parts than a result channel through Qt, and no storage permissions.
 *
 * Started from Python with a {@code ctod-pick://images} link (QDesktopServices.openUrl).
 */
public class ImagePickActivity extends Activity {

    private static final String TAG = "CToD";
    private static final int PICK = 4711;
    private static final String FOLDER = "picked";
    private static final String READY = "ready.txt";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Uri data = getIntent().getData();
        if (data == null || !"images".equals(data.getHost())) {
            finish();
            return;
        }
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("image/*");
        intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        try {
            startActivityForResult(intent, PICK);
        } catch (Exception e) {
            Log.w(TAG, "cannot open the image picker: " + e);
            finish();
        }
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != PICK) {
            return;
        }
        File dir = new File(getFilesDir(), FOLDER);
        clear(dir);
        List<Uri> uris = new ArrayList<Uri>();
        if (result == RESULT_OK && data != null) {
            ClipData clip = data.getClipData();
            if (clip != null) {
                for (int i = 0; i < clip.getItemCount(); i++) {
                    uris.add(clip.getItemAt(i).getUri());
                }
            } else if (data.getData() != null) {
                uris.add(data.getData());
            }
        }
        int copied = 0;
        for (Uri uri : uris) {
            if (copy(uri, dir)) {
                copied++;
            }
        }
        if (copied > 0) {
            // The marker is written last: the app only looks for the images once it exists.
            write(new File(dir, READY), String.valueOf(copied).getBytes());
        }
        back();
    }

    /** Brings the app's activity to the front again (it is singleTask, so it is not recreated). */
    private void back() {
        Intent intent = new Intent(this, CtodActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        try {
            startActivity(intent);
        } catch (Exception e) {
            Log.w(TAG, "cannot return to the app: " + e);
        }
        finish();
    }

    private boolean copy(Uri uri, File dir) {
        File target = new File(dir, UUID.randomUUID().toString().replace("-", "") + suffix(uri));
        try (InputStream in = getContentResolver().openInputStream(uri);
             OutputStream out = new FileOutputStream(target)) {
            if (in == null) {
                return false;
            }
            byte[] buffer = new byte[8192];
            int read;
            while ((read = in.read(buffer)) > 0) {
                out.write(buffer, 0, read);
            }
            return true;
        } catch (Exception e) {
            Log.w(TAG, "cannot copy " + uri + ": " + e);
            target.delete();
            return false;
        }
    }

    private String suffix(Uri uri) {
        String type = getContentResolver().getType(uri);
        if (type != null) {
            switch (type.toLowerCase(Locale.US)) {
                case "image/png":
                    return ".png";
                case "image/gif":
                    return ".gif";
                case "image/bmp":
                    return ".bmp";
                case "image/webp":
                    return ".webp";
                default:
                    break;
            }
        }
        return ".jpg";
    }

    private static void clear(File dir) {
        if (!dir.isDirectory()) {
            dir.mkdirs();
            return;
        }
        File[] files = dir.listFiles();
        if (files == null) {
            return;
        }
        for (File file : files) {
            file.delete();
        }
    }

    private static void write(File file, byte[] data) {
        try (OutputStream out = new FileOutputStream(file)) {
            out.write(data);
        } catch (Exception e) {
            Log.w(TAG, "cannot write " + file + ": " + e);
        }
    }
}
