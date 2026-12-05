package org.ctod.ctod;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/**
 * Posts the reminder notification when the AlarmManager alarm scheduled by
 * {@link ReminderScheduler} fires.
 *
 * A receiver rather than a service: Android 8+ refuses to start a background service (and
 * Android 12+ refuses to promote one to a foreground service) from an alarm, while a broadcast
 * is delivered to an app that is not running. This is why {@code ReminderReceiver} is declared
 * by deploy.sh (see patch_p4a_manifest_template) - python-for-android has no option for it.
 *
 * The notification is only shown when the app has POST_NOTIFICATIONS (Android 13+); the alarm
 * still fires without it.
 */
public class ReminderReceiver extends BroadcastReceiver {

    private static final String CHANNEL_ID = "ctod-reminders";

    @Override
    public void onReceive(Context context, Intent intent) {
        try {
            ReminderScheduler.ensureChannel(context);
            NotificationManager manager = (NotificationManager)
                    context.getSystemService(Context.NOTIFICATION_SERVICE);
            if (manager == null) {
                return;
            }
            int id = intent.getIntExtra("id", 0);
            manager.notify(id, build(context, intent, id));
        } catch (Exception e) {
            // a failed notification must not crash the app
            android.util.Log.w("CToD", "cannot post reminder: " + e);
        }
    }

    private static Notification build(Context context, Intent intent, int id) {
        String title = intent.getStringExtra("title");
        String body = intent.getStringExtra("body");
        if (title == null || title.isEmpty()) {
            title = "CToD";
        }
        if (body == null) {
            body = "";
        }

        Notification.Builder builder = new Notification.Builder(context, CHANNEL_ID);
        builder.setContentTitle(title)
                .setContentText(body)
                .setStyle(new Notification.BigTextStyle().bigText(body))
                .setSmallIcon(android.R.drawable.ic_popup_reminder)
                .setAutoCancel(true);
        Intent launch = context.getPackageManager().getLaunchIntentForPackage(
                context.getPackageName());
        if (launch != null) {
            launch.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            builder.setContentIntent(PendingIntent.getActivity(context, id, launch,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        }
        return builder.build();
    }
}
