package org.ctod.ctod;

import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.FileObserver;
import android.util.Log;

import org.kivy.android.PythonActivity;

/**
 * The launcher activity: python-for-android starts Python here (see PythonActivity), and this
 * subclass additionally keeps the reminder alarms in sync and asks for the notification
 * permission on Android 13+.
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
}
