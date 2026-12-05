package org.ctod.ctod;

import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.media.AudioAttributes;
import android.media.Ringtone;
import android.media.RingtoneManager;
import android.net.Uri;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.util.Log;

import java.util.concurrent.TimeUnit;

/**
 * Rings like an alarm clock when a reminder is due: plays the system alarm ringtone and vibrates
 * until the user stops it (notification action or the full-screen {@link ReminderAlarmActivity}),
 * opens CToD, or the safety cap is reached.
 *
 * A foreground service because the alarm has to keep playing while the app is in the background:
 * a notification sound plays once, and a background process that is not a foreground service is
 * frozen by the system (and by MIUI) within seconds.
 *
 * Started by {@link ReminderReceiver}; the alarm is an alarm-clock alarm, which is allowed to
 * start a foreground service from the background.
 */
public class ReminderRingService extends Service {

    static final String ACTION_STOP = "org.ctod.ctod.action.STOP_RINGING";
    /** Safety cap only: a clock alarm also gives up when nobody answers. */
    private static final long RING_TIMEOUT_MS = TimeUnit.MINUTES.toMillis(10);
    private static final long[] VIBRATION = {0, 700, 800, 700, 800, 700, 800, 700};

    private static final String TAG = "CToD";

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable timeout = () -> stopRinging(true);
    private Ringtone ringtone;
    private Vibrator vibrator;
    private Intent reminder;

    static void stop(Context context) {
        try {
            context.startService(new Intent(context, ReminderRingService.class)
                    .setAction(ACTION_STOP));
        } catch (Exception e) {
            Log.w(TAG, "cannot stop the ringing service: " + e);
        }
    }

    /** Stops the ringing and its notification outright (used by "snooze"). */
    static void cancel(Context context) {
        try {
            context.stopService(new Intent(context, ReminderRingService.class));
        } catch (Exception e) {
            Log.w(TAG, "cannot cancel the ringing service: " + e);
        }
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onCreate() {
        super.onCreate();
        ReminderNotifications.ensureChannels(this);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? null : intent.getAction();
        if (ACTION_STOP.equals(action)) {
            if (reminder == null) {
                stopSelf(startId);  // nothing was ringing
                return START_NOT_STICKY;
            }
            stopRinging(true);
            return START_NOT_STICKY;
        }
        if (intent != null) {
            reminder = new Intent(intent);
        }
        if (reminder == null) {
            stopSelf(startId);
            return START_NOT_STICKY;
        }

        int id = reminder.getIntExtra("id", 0);
        try {
            startForeground(id, ReminderNotifications.build(this, reminder, false, true));
        } catch (Exception e) {
            // Foreground services can be refused when the app is in the background; fall back to
            // a notification whose channel plays the alarm ringtone (once).
            Log.w(TAG, "cannot ring in the foreground: " + e);
            ReminderNotifications.post(this, reminder);
            stopSelf(startId);
            return START_NOT_STICKY;
        }

        startRinging();
        handler.removeCallbacks(timeout);
        handler.postDelayed(timeout, RING_TIMEOUT_MS);
        return START_NOT_STICKY;
    }

    @Override
    public void onDestroy() {
        handler.removeCallbacks(timeout);
        stopSound();
        super.onDestroy();
    }

    private void startRinging() {
        if (ringtone != null) {
            return;  // already ringing (another reminder came due)
        }
        try {
            Uri uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM);
            if (uri == null) {
                uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE);
            }
            Ringtone alarm = RingtoneManager.getRingtone(this, uri);
            if (alarm == null) {
                return;
            }
            alarm.setAudioAttributes(new AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_ALARM)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                    .build());
            alarm.setLooping(true);
            alarm.play();
            ringtone = alarm;
        } catch (Exception e) {
            Log.w(TAG, "cannot play the alarm ringtone: " + e);
        }
        startVibrating();
    }

    /** Vibration is repeated for the whole ringing, like a clock alarm (a channel pattern only
     * runs once). */
    private void startVibrating() {
        try {
            if (vibrator == null) {
                vibrator = (Vibrator) getSystemService(VIBRATOR_SERVICE);
            }
            if (vibrator != null && vibrator.hasVibrator()) {
                vibrator.vibrate(VibrationEffect.createWaveform(VIBRATION, 0));
            }
        } catch (Exception e) {
            Log.w(TAG, "cannot vibrate: " + e);
        }
    }

    private void stopSound() {
        if (vibrator != null) {
            try {
                vibrator.cancel();
            } catch (Exception e) {
                Log.w(TAG, "cannot stop vibrating: " + e);
            }
            vibrator = null;
        }
        if (ringtone == null) {
            return;
        }
        try {
            ringtone.stop();
        } catch (Exception e) {
            Log.w(TAG, "cannot stop the alarm ringtone: " + e);
        }
        ringtone = null;
    }

    private void stopRinging(boolean keepNotification) {
        handler.removeCallbacks(timeout);
        stopSound();
        if (keepNotification && reminder != null) {
            // Leave the reminder in the notification shade, silent and dismissible.
            NotificationManager manager =
                    (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (manager != null) {
                manager.notify(reminder.getIntExtra("id", 0),
                        ReminderNotifications.build(this, reminder, false, false));
            }
        }
        stopForeground(STOP_FOREGROUND_DETACH);
        stopSelf();
    }
}
