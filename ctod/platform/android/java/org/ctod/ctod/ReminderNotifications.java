package org.ctod.ctod;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.graphics.drawable.Icon;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.net.Uri;

/**
 * The reminder notification and its channels, shared by {@link ReminderReceiver} and
 * {@link ReminderRingService}.
 *
 * Two channels, because the ringing service plays the alarm ringtone itself (a channel sound
 * plays only once):
 * <ul>
 *   <li>{@link #ALERT_CHANNEL} - silent, used while the service rings and for the notification
 *       that stays after the ringing stops.</li>
 *   <li>{@link #ALARM_CHANNEL} - the system alarm ringtone, used by the fallback notification
 *       when the service cannot run in the foreground.</li>
 * </ul>
 */
final class ReminderNotifications {

    static final String ALERT_CHANNEL = "ctod-reminders-alert";
    static final String ALARM_CHANNEL = "ctod-reminders-alarm";
    private static final String LEGACY_CHANNEL = "ctod-reminders";

    /** Alarm-like pattern: repeats while the notification is new, like a clock alarm. */
    private static final long[] VIBRATION = {0, 700, 800, 700, 800, 700, 800, 700};

    private ReminderNotifications() {
    }

    static void ensureChannels(Context context) {
        NotificationManager manager =
                (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (manager == null) {
            return;
        }
        // Older builds used a single channel with the default notification sound.
        if (manager.getNotificationChannel(LEGACY_CHANNEL) != null) {
            manager.deleteNotificationChannel(LEGACY_CHANNEL);
        }

        NotificationChannel alert = new NotificationChannel(
                ALERT_CHANNEL, "CToD reminders", NotificationManager.IMPORTANCE_HIGH);
        alert.setDescription("Reminders for todos with an alarm");
        alert.setSound(null, null);  // the ringing service plays the sound
        alert.enableVibration(true);
        alert.setVibrationPattern(VIBRATION);
        alert.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        manager.createNotificationChannel(alert);

        NotificationChannel alarm = new NotificationChannel(
                ALARM_CHANNEL, "CToD reminders (alarm sound)",
                NotificationManager.IMPORTANCE_HIGH);
        alarm.setDescription("Reminders when the alarm ringtone cannot be played");
        Uri sound = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM);
        alarm.setSound(sound, new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_ALARM)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                .build());
        alarm.enableVibration(true);
        alarm.setVibrationPattern(VIBRATION);
        alarm.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        manager.createNotificationChannel(alarm);
    }

    /**
     * ringing: shown while the service plays the alarm ringtone (ongoing, with a stop action);
     * withSound: use the alarm-sound channel (fallback, plays the ringtone once).
     */
    static Notification build(Context context, Intent reminder, boolean withSound,
                              boolean ringing) {
        int id = reminder.getIntExtra("id", 0);
        String title = reminder.getStringExtra("title");
        String body = reminder.getStringExtra("body");
        if (title == null || title.isEmpty()) {
            title = "CToD";
        }
        if (body == null) {
            body = "";
        }

        Notification.Builder builder = new Notification.Builder(
                context, withSound ? ALARM_CHANNEL : ALERT_CHANNEL);
        builder.setContentTitle(title)
                .setContentText(body)
                .setStyle(new Notification.BigTextStyle().bigText(body))
                .setSmallIcon(android.R.drawable.ic_popup_reminder)
                .setCategory(Notification.CATEGORY_ALARM)
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setPriority(Notification.PRIORITY_MAX)
                .setAutoCancel(!ringing)
                .setOngoing(ringing);
        Intent launch = context.getPackageManager().getLaunchIntentForPackage(
                context.getPackageName());
        if (launch != null) {
            launch.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            builder.setContentIntent(PendingIntent.getActivity(context, id, launch,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        }
        if (ringing) {
            // The full-screen screen, so the alarm is answered without unlocking the phone.
            Intent screen = new Intent(context, ReminderAlarmActivity.class);
            screen.putExtras(reminder);
            builder.setFullScreenIntent(PendingIntent.getActivity(context, id, screen,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE), true);

            Intent stop = new Intent(context, ReminderRingService.class)
                    .setAction(ReminderRingService.ACTION_STOP);
            builder.addAction(new Notification.Action.Builder(
                    Icon.createWithResource(context, android.R.drawable.ic_menu_close_clear_cancel),
                    "停止",
                    PendingIntent.getService(context, id, stop,
                            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE))
                    .build());

            Intent snooze = new Intent(context, ReminderReceiver.class)
                    .setAction(ReminderReceiver.ACTION_SNOOZE);
            snooze.putExtras(reminder);
            builder.addAction(new Notification.Action.Builder(
                    Icon.createWithResource(context, android.R.drawable.ic_popup_reminder),
                    "稍后提醒",
                    PendingIntent.getBroadcast(context, id, snooze,
                            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE))
                    .build());
        }
        return builder.build();
    }

    /** Fallback: a notification whose channel plays the alarm ringtone once. */
    static void post(Context context, Intent reminder) {
        NotificationManager manager =
                (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (manager != null) {
            manager.notify(reminder.getIntExtra("id", 0),
                    build(context, reminder, true, false));
        }
    }

    static void cancel(Context context, int id) {
        NotificationManager manager =
                (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (manager != null) {
            manager.cancel(id);
        }
    }
}
