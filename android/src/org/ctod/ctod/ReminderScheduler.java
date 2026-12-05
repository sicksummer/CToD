package org.ctod.ctod;

import android.app.AlarmManager;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.util.HashSet;
import java.util.Set;

/**
 * Keeps AlarmManager alarms in sync with reminders.json.
 *
 * The Python side (todo/reminders.py, AndroidNotifier) writes the reminders it wants to be
 * notified about; this class turns them into alarms that start {@link ReminderReceiver},
 * which posts the notification, so reminders also fire while the app is not running.
 */
final class ReminderScheduler {

    private static final String TAG = "CToD";
    private static final String FILE_NAME = "reminders.json";
    private static final String CHANNEL_ID = "ctod-reminders";
    private static final String PREFS_NAME = "ctod-reminders";
    private static final String PREFS_SCHEDULED = "scheduled";

    private ReminderScheduler() {
    }

    /** Notification channel for reminders; harmless to call repeatedly. */
    static void ensureChannel(Context context) {
        NotificationManager manager =
                (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (manager == null || manager.getNotificationChannel(CHANNEL_ID) != null) {
            return;
        }
        NotificationChannel channel = new NotificationChannel(
                CHANNEL_ID, "CToD reminders", NotificationManager.IMPORTANCE_HIGH);
        channel.setDescription("Reminders for todos with an alarm");
        manager.createNotificationChannel(channel);
    }

    /** Re-reads reminders.json and schedules/cancels alarms so they match the file. */
    static void sync(Context context) {
        ensureChannel(context);
        Set<Integer> previous = scheduledIds(context);
        Set<Integer> current = new HashSet<>();
        String json = read(context);
        if (json != null) {
            try {
                JSONArray array = new JSONArray(json);
                long now = System.currentTimeMillis();
                for (int i = 0; i < array.length(); i++) {
                    JSONObject item = array.getJSONObject(i);
                    long time = item.optLong("time", 0);
                    if (time <= now) {
                        continue;  // due already; Python schedules the next occurrence
                    }
                    int id = item.optInt("id", 0);
                    schedule(context, id, item.optString("title", ""), item.optString("body", ""),
                            time);
                    current.add(id);
                }
            } catch (Exception e) {
                Log.w(TAG, "cannot parse reminders: " + e);
            }
        }
        for (int id : previous) {
            if (!current.contains(id)) {
                cancel(context, id);
            }
        }
        saveScheduledIds(context, current);
    }

    private static void schedule(Context context, int id, String title, String body, long time) {
        AlarmManager manager = (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
        if (manager == null) {
            return;
        }
        PendingIntent pending = pendingIntent(context, id, title, body);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && !manager.canScheduleExactAlarms()) {
            manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, time, pending);
            return;
        }
        // An alarm clock alarm is the only kind the system always delivers to a background app:
        // Chinese ROMs (MIUI/HyperOS) freeze apps that are not in their autostart list and cache
        // ordinary alarms instead of firing them (logcat: "GreezeManager: cached alarm!").
        AlarmManager.AlarmClockInfo info = new AlarmManager.AlarmClockInfo(time, showIntent(context));
        manager.setAlarmClock(info, pending);
    }

    /** Opened when the user taps the alarm icon the system shows for alarm clock alarms. */
    private static PendingIntent showIntent(Context context) {
        Intent intent = new Intent(context, CtodActivity.class);
        intent.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        return PendingIntent.getActivity(context, 0, intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static void cancel(Context context, int id) {
        AlarmManager manager = (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
        if (manager != null) {
            manager.cancel(pendingIntent(context, id, "", ""));
        }
    }

    private static PendingIntent pendingIntent(Context context, int id, String title, String body) {
        Intent intent = new Intent(context, ReminderReceiver.class);
        intent.putExtra("id", id);
        intent.putExtra("title", title);
        intent.putExtra("body", body);
        // A broadcast, not a service start: only broadcasts are delivered to an app that is not
        // running (see ReminderReceiver).
        return PendingIntent.getBroadcast(context, id, intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    /** The file is written by Python; a missing or unreadable file means "no reminders". */
    private static String read(Context context) {
        File file = new File(context.getFilesDir(), FILE_NAME);
        if (!file.isFile()) {
            return null;
        }
        try (FileInputStream in = new FileInputStream(file);
             ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[8192];
            int read;
            while ((read = in.read(buffer)) > 0) {
                out.write(buffer, 0, read);
            }
            return out.toString("UTF-8");
        } catch (Exception e) {
            Log.w(TAG, "cannot read " + FILE_NAME + ": " + e);
            return null;
        }
    }

    private static Set<Integer> scheduledIds(Context context) {
        Set<Integer> ids = new HashSet<>();
        SharedPreferences prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        for (String value : prefs.getStringSet(PREFS_SCHEDULED, new HashSet<String>())) {
            try {
                ids.add(Integer.parseInt(value));
            } catch (NumberFormatException ignored) {
                // drop values that are not ids
            }
        }
        return ids;
    }

    private static void saveScheduledIds(Context context, Set<Integer> ids) {
        Set<String> values = new HashSet<>();
        for (int id : ids) {
            values.add(Integer.toString(id));
        }
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                .edit()
                .putStringSet(PREFS_SCHEDULED, values)
                .apply();
    }
}
