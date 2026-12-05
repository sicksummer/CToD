package org.ctod.ctod;

import android.app.NotificationManager;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.FileObserver;
import android.provider.Settings;
import android.util.Log;

import org.kivy.android.PythonActivity;

/**
 * The launcher activity: python-for-android starts Python here (see PythonActivity), and this
 * subclass additionally keeps the reminder alarms in sync and asks for the permissions the alarm
 * needs (notifications on Android 13+, full-screen notifications on Android 14+).
 */
public class CtodActivity extends PythonActivity {

    private static final String TAG = "CToD";
    private static final String REMINDERS_FILE = "reminders.json";
    private FileObserver reminderWatcher;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        ReminderScheduler.sync(this);
        watchReminders();
        requestNotificationPermission();
        requestFullScreenPermission();
        // Opening the app is an answer to the reminder; stop a ringtone that is still playing.
        ReminderRingService.stop(this);
    }

    @Override
    protected void onResume() {
        super.onResume();
        ReminderScheduler.sync(this);
    }

    @Override
    public void onDestroy() {
        if (reminderWatcher != null) {
            reminderWatcher.stopWatching();
            reminderWatcher = null;
        }
        super.onDestroy();
    }

    /**
     * Python rewrites reminders.json whenever the todo list changes; watching the data folder is
     * how a change made in the app reaches the alarms without a JNI bridge.
     */
    @SuppressWarnings("deprecation")  // FileObserver(File, int) needs API 29; minSdk is 28
    private void watchReminders() {
        if (reminderWatcher != null) {
            return;
        }
        int events = FileObserver.CLOSE_WRITE | FileObserver.MOVED_TO | FileObserver.CREATE
                | FileObserver.DELETE;
        reminderWatcher = new FileObserver(getFilesDir().getAbsolutePath(), events) {
            @Override
            public void onEvent(int event, String path) {
                if (REMINDERS_FILE.equals(path)) {
                    ReminderScheduler.sync(CtodActivity.this);
                }
            }
        };
        reminderWatcher.startWatching();
    }

    private void requestNotificationPermission() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) {
            return;
        }
        if (checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                == PackageManager.PERMISSION_GRANTED) {
            return;
        }
        try {
            requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 1);
        } catch (Exception e) {
            Log.w(TAG, "cannot request the notification permission: " + e);
        }
    }

    /**
     * Android 14+ shows the alarm screen over the lock screen only when the user allowed
     * full-screen notifications; send them to that settings page once, instead of letting the
     * alarm silently degrade to a heads-up notification.
     */
    private void requestFullScreenPermission() {
        if (Build.VERSION.SDK_INT < 34) {
            return;
        }
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (manager == null || manager.canUseFullScreenIntent()) {
            return;
        }
        SharedPreferences prefs = getSharedPreferences("ctod-reminders", MODE_PRIVATE);
        if (prefs.getBoolean("fullScreenAsked", false)) {
            return;
        }
        prefs.edit().putBoolean("fullScreenAsked", true).apply();
        try {
            startActivity(new Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT,
                    Uri.parse("package:" + getPackageName())));
        } catch (Exception e) {
            Log.w(TAG, "cannot open the full-screen notification settings: " + e);
        }
    }
}
