package org.ctod.ctod;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.text.format.DateFormat;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.Date;

/**
 * The full-screen alarm screen: shown by the notification's full-screen intent, also over the
 * lock screen and with the screen turned on, like a clock alarm.
 *
 * 停止 dismisses the reminder; 稍后提醒 stops the ringing, removes the notification and rings
 * again 5 minutes later. Both also work while the phone is locked.
 */
public class ReminderAlarmActivity extends Activity {

    private static final long SNOOZE_MS = 5 * 60 * 1000;

    private static final int BACKGROUND = 0xFF11151A;
    private static final int TEXT = 0xFFFFFFFF;
    private static final int TEXT_DIM = 0xB3FFFFFF;
    private static final int ACCENT = 0xFFFFB300;

    private Intent reminder;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        reminder = new Intent(getIntent());
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(true);
            setTurnScreenOn(true);
        } else {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED
                    | WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON);
        }
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setContentView(buildView());
        // The alarm starts the receiver and this screen at the same time; ringing is idempotent.
        Intent ring = new Intent(this, ReminderRingService.class);
        ring.putExtras(reminder);
        startForegroundService(ring);
    }

    @Override
    public void onBackPressed() {
        dismiss(false);
    }

    private void dismiss(boolean snooze) {
        if (snooze) {
            stopService(new Intent(this, ReminderRingService.class));
            ReminderNotifications.cancel(this, reminder.getIntExtra("id", 0));
            ReminderScheduler.snooze(this, reminder, SNOOZE_MS);
        } else {
            ReminderRingService.stop(this);  // keeps a dismissible notification behind
        }
        finish();
    }

    private LinearLayout buildView() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.CENTER_HORIZONTAL);
        root.setBackgroundColor(BACKGROUND);
        root.setPadding(dp(28), dp(72), dp(28), dp(32));

        TextView clock = new TextView(this);
        // Follows the system 12/24-hour setting, like the clock app.
        clock.setText(DateFormat.getTimeFormat(this).format(new Date()));
        clock.setTextColor(TEXT);
        clock.setTextSize(TypedValue.COMPLEX_UNIT_SP, 68);
        clock.setGravity(Gravity.CENTER);
        root.addView(clock);

        TextView title = new TextView(this);
        title.setText(text("title", "CToD"));
        title.setTextColor(TEXT);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 26);
        title.setGravity(Gravity.CENTER);
        title.setPadding(0, dp(16), 0, 0);
        root.addView(title);

        TextView body = new TextView(this);
        body.setText(text("body", ""));
        body.setTextColor(TEXT_DIM);
        body.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17);
        body.setGravity(Gravity.CENTER);
        body.setPadding(0, dp(10), 0, 0);
        root.addView(body);

        // Push the buttons towards the bottom of the screen.
        LinearLayout spacer = new LinearLayout(this);
        root.addView(spacer, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        root.addView(button("停止", 0xFF2A2F36, TEXT, v -> dismiss(false)), buttonParams());
        root.addView(button("稍后提醒 5 分钟", 0x00000000, ACCENT, v -> dismiss(true)),
                buttonParams());
        return root;
    }

    private Button button(String label, int background, int textColor,
                          android.view.View.OnClickListener listener) {
        Button button = new Button(this);
        button.setText(label);
        button.setTextColor(textColor);
        button.setTextSize(TypedValue.COMPLEX_UNIT_SP, 19);
        button.setAllCaps(false);
        GradientDrawable shape = new GradientDrawable();
        shape.setCornerRadius(dp(30));
        shape.setColor(background);
        if (background == 0) {
            shape.setStroke(dp(2), ACCENT);
        }
        button.setBackground(shape);
        button.setOnClickListener(listener);
        button.setPadding(0, dp(8), 0, dp(8));
        return button;
    }

    private LinearLayout.LayoutParams buttonParams() {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(60));
        params.topMargin = dp(14);
        return params;
    }

    private String text(String key, String fallback) {
        String value = reminder.getStringExtra(key);
        return value == null || value.isEmpty() ? fallback : value;
    }

    private int dp(int value) {
        return Math.round(getResources().getDisplayMetrics().density * value);
    }
}
