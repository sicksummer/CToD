package org.ctod.ctod;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.util.Log;

/**
 * Starts the ringing when the AlarmManager alarm scheduled by {@link ReminderScheduler} fires, and
 * handles the "snooze" action of the alarm notification.
 *
 * A broadcast receiver is the entry point because a broadcast is delivered to an app that is not
 * running (Android 8+ refuses to start a plain background service from an alarm). The alarm is an
 * alarm-clock alarm, which is allowed to start a foreground service - that is what
 * {@link ReminderRingService} does, so it can ring like a clock alarm.
 *
 * {@code ReminderReceiver}, {@code ReminderRingService} and {@code ReminderAlarmActivity} are
 * declared in the manifest by deploy.sh (see add_reminder_receiver): python-for-android has no
 * option for extra components.
 */
public class ReminderReceiver extends BroadcastReceiver {

    static final String ACTION_SNOOZE = "org.ctod.ctod.action.SNOOZE";
    private static final long SNOOZE_MS = 5 * 60 * 1000;

    private static final String TAG = "CToD";

    @Override
    public void onReceive(Context context, Intent intent) {
        try {
            ReminderNotifications.ensureChannels(context);
            if (ACTION_SNOOZE.equals(intent.getAction())) {
                ReminderRingService.cancel(context);
                ReminderNotifications.cancel(context, intent.getIntExtra("id", 0));
                ReminderScheduler.snooze(context, intent, SNOOZE_MS);
                return;
            }
            Intent ring = new Intent(context, ReminderRingService.class);
            ring.putExtras(intent);
            context.startForegroundService(ring);
        } catch (Exception e) {
            // Never let a reminder crash the app; a notification is better than nothing.
            Log.w(TAG, "cannot start the ringing service: " + e);
            ReminderNotifications.post(context, intent);
        }
    }
}
