#!/usr/bin/env python3
"""Yuki: music/video notification with controls (previous / play-pause / next / close) outside the app.

Run AFTER widget.py (it rewrites YukiAudioService.java + YukiAudioPlugin.java that widget.py created)
and BEFORE the Gradle build. Safe: if those files are missing it prints a notice and does nothing.

What the phone gets
  * a media notification with 4 buttons (works on the lock screen and the notification shade)
  * Bluetooth / headset buttons and the system media controls (Android MediaSession)
  * the buttons are forwarded to the web page as the 'mediaAction' event (play/pause/next/prev)
"""
import json, os, sys

cfg = json.load(open('capacitor.config.json')) if os.path.exists('capacitor.config.json') else {}
PKG = cfg.get('appId', 'com.yuki.tracker')
JAVA = os.path.join('android', 'app', 'src', 'main', 'java', *PKG.split('.'))
svc = os.path.join(JAVA, 'YukiAudioService.java')
plg = os.path.join(JAVA, 'YukiAudioPlugin.java')
if not (os.path.exists(svc) and os.path.exists(plg)):
    print('media.py: SKIPPED - YukiAudioService/Plugin not found (run widget.py first)')
    sys.exit(0)

SERVICE = r'''package __PKG__;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.ServiceInfo;
import android.media.MediaMetadata;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;

/** Foreground service: keeps the app alive while music/video plays and shows a media notification with buttons. */
public class YukiAudioService extends Service {
    static volatile boolean running = false;
    static volatile YukiAudioService inst = null;

    static final String A_PLAY = "__PKG__.MEDIA_PLAY";
    static final String A_PAUSE = "__PKG__.MEDIA_PAUSE";
    static final String A_NEXT = "__PKG__.MEDIA_NEXT";
    static final String A_PREV = "__PKG__.MEDIA_PREV";
    static final String A_STOP = "__PKG__.MEDIA_STOP";

    private PowerManager.WakeLock lock;
    private MediaSession session;
    private BroadcastReceiver rcv;
    private final Handler main = new Handler(Looper.getMainLooper());
    private boolean playing = true;
    private String title = "Yuki";
    private String text = "";

    @Override public IBinder onBind(Intent i) { return null; }

    @Override
    public void onCreate() {
        super.onCreate();
        inst = this;
        try {
            session = new MediaSession(this, "Yuki");
            session.setCallback(new MediaSession.Callback() {
                @Override public void onPlay() { YukiAudioPlugin.send("play"); }
                @Override public void onPause() { YukiAudioPlugin.send("pause"); }
                @Override public void onStop() { YukiAudioPlugin.send("pause"); }
                @Override public void onSkipToNext() { YukiAudioPlugin.send("next"); }
                @Override public void onSkipToPrevious() { YukiAudioPlugin.send("prev"); }
            });
            session.setActive(true);
        } catch (Throwable t) { session = null; }
        try {
            rcv = new BroadcastReceiver() {
                @Override
                public void onReceive(Context c, Intent in) {
                    String a = in == null ? null : in.getAction();
                    if (a == null) return;
                    if (a.equals(A_PLAY)) YukiAudioPlugin.send("play");
                    else if (a.equals(A_PAUSE)) YukiAudioPlugin.send("pause");
                    else if (a.equals(A_NEXT)) YukiAudioPlugin.send("next");
                    else if (a.equals(A_PREV)) YukiAudioPlugin.send("prev");
                    else if (a.equals(A_STOP)) { YukiAudioPlugin.send("stop"); stopSelf(); }
                }
            };
            IntentFilter f = new IntentFilter();
            f.addAction(A_PLAY); f.addAction(A_PAUSE); f.addAction(A_NEXT); f.addAction(A_PREV); f.addAction(A_STOP);
            if (Build.VERSION.SDK_INT >= 33) registerReceiver(rcv, f, Context.RECEIVER_NOT_EXPORTED);
            else registerReceiver(rcv, f);
        } catch (Throwable t) { rcv = null; }
    }

    @Override
    public int onStartCommand(Intent i, int flags, int startId) {
        String t = i == null ? null : i.getStringExtra("title");
        String x = i == null ? null : i.getStringExtra("text");
        boolean p = i == null || i.getBooleanExtra("playing", true);
        apply(t, x, p);
        return START_NOT_STICKY;
    }

    /** start() calls waiting to hear whether the notification really came up. */
    static final java.util.Queue<com.getcapacitor.PluginCall> pending = new java.util.concurrent.ConcurrentLinkedQueue<>();

    private static void answer(String error) {
        com.getcapacitor.PluginCall c;
        while ((c = pending.poll()) != null) {
            if (error == null) c.resolve(); else c.reject(error);
        }
    }

    /** Called by the plugin (any thread). Updates the notification without starting the service again. */
    void apply(final String t, final String x, final boolean p) {
        main.post(new Runnable() { @Override public void run() { applyNow(t, x, p); } });
    }

    private PendingIntent pi(String action, int code) {
        Intent in = new Intent(action).setPackage(getPackageName());
        return PendingIntent.getBroadcast(this, code, in, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private void applyNow(String t, String x, boolean p) {
        try {
            if (t != null && t.length() > 0) title = t;
            if (x != null) text = x;
            playing = p;

            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (Build.VERSION.SDK_INT >= 26) {
                NotificationChannel ch = new NotificationChannel("yuki_audio", "Jukebox playback", NotificationManager.IMPORTANCE_LOW);
                ch.setShowBadge(false);
                nm.createNotificationChannel(ch);
            }
            if (session != null) {
                try {
                    session.setMetadata(new MediaMetadata.Builder()
                        .putString(MediaMetadata.METADATA_KEY_TITLE, title)
                        .putString(MediaMetadata.METADATA_KEY_ARTIST, text)
                        .build());
                    long acts = PlaybackState.ACTION_PLAY | PlaybackState.ACTION_PAUSE | PlaybackState.ACTION_PLAY_PAUSE
                        | PlaybackState.ACTION_SKIP_TO_NEXT | PlaybackState.ACTION_SKIP_TO_PREVIOUS;
                    session.setPlaybackState(new PlaybackState.Builder()
                        .setActions(acts)
                        .setState(playing ? PlaybackState.STATE_PLAYING : PlaybackState.STATE_PAUSED, PlaybackState.PLAYBACK_POSITION_UNKNOWN, 1f)
                        .build());
                } catch (Throwable t2) { }
            }

            Intent open = getPackageManager().getLaunchIntentForPackage(getPackageName());
            PendingIntent openPi = open == null ? null : PendingIntent.getActivity(this, 7002, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, "yuki_audio") : new Notification.Builder(this);
            b.setSmallIcon(R.drawable.ic_yuki_notify);
            b.setContentTitle(title);
            b.setContentText(text);
            b.setShowWhen(false);
            b.setOngoing(true);
            b.setVisibility(Notification.VISIBILITY_PUBLIC);
            if (openPi != null) b.setContentIntent(openPi);
            b.setDeleteIntent(pi(A_STOP, 5));
            b.addAction(new Notification.Action.Builder(android.R.drawable.ic_media_previous, "Previous", pi(A_PREV, 1)).build());
            if (playing) b.addAction(new Notification.Action.Builder(android.R.drawable.ic_media_pause, "Pause", pi(A_PAUSE, 2)).build());
            else b.addAction(new Notification.Action.Builder(android.R.drawable.ic_media_play, "Play", pi(A_PLAY, 2)).build());
            b.addAction(new Notification.Action.Builder(android.R.drawable.ic_media_next, "Next", pi(A_NEXT, 3)).build());
            b.addAction(new Notification.Action.Builder(android.R.drawable.ic_menu_close_clear_cancel, "Close", pi(A_STOP, 4)).build());
            Notification.MediaStyle st = new Notification.MediaStyle().setShowActionsInCompactView(0, 1, 2);
            if (session != null) st.setMediaSession(session.getSessionToken());
            b.setStyle(st);
            Notification n = b.build();

            if (Build.VERSION.SDK_INT >= 29) startForeground(7002, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
            else startForeground(7002, n);

            if (playing) {
                if (lock == null) {
                    PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
                    lock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "yuki:jukebox");
                    lock.setReferenceCounted(false);
                }
                if (!lock.isHeld()) lock.acquire(6 * 60 * 60 * 1000L);
            } else if (lock != null && lock.isHeld()) {
                lock.release();
            }
            running = true;
            answer(null);
        } catch (Throwable t3) {
            answer("media notification failed: " + t3);
            android.util.Log.e("YukiAudio", "notification failed", t3);
            if (!running) stopSelf();
        }
    }

    @Override
    public void onDestroy() {
        running = false;
        inst = null;
        try { if (lock != null && lock.isHeld()) lock.release(); } catch (Throwable t) { }
        lock = null;
        try { if (rcv != null) unregisterReceiver(rcv); } catch (Throwable t) { }
        try { if (session != null) { session.setActive(false); session.release(); } } catch (Throwable t) { }
        try { ((NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE)).cancel(7002); } catch (Throwable t) { }
        super.onDestroy();
    }
}
'''.replace('__PKG__', PKG)

PLUGIN = r'''package __PKG__;

import android.content.Intent;
import android.os.Build;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/** start({title,text,playing}) shows/updates the media notification, stop() removes it.
 *  Button presses come back to the page as the 'mediaAction' event ({action: play|pause|next|prev}). */
@CapacitorPlugin(name = "YukiAudio")
public class YukiAudioPlugin extends Plugin {
    static volatile YukiAudioPlugin inst;

    @Override
    public void load() { inst = this; }

    static void send(String action) {
        try {
            YukiAudioPlugin p = inst;
            if (p == null) return;
            JSObject o = new JSObject();
            o.put("action", action);
            p.notifyListeners("mediaAction", o);
        } catch (Throwable t) { }
    }

    @PluginMethod
    public void start(PluginCall call) {
        try {
            String title = call.getString("title", "Yuki");
            String text = call.getString("text", "");
            Boolean pl = call.getBoolean("playing", true);
            boolean playing = pl == null || pl.booleanValue();
            YukiAudioService s = YukiAudioService.inst;
            YukiAudioService.pending.add(call);
            if (s != null) {
                s.apply(title, text, playing);
            } else {
                Intent i = new Intent(getContext(), YukiAudioService.class)
                    .putExtra("title", title)
                    .putExtra("text", text)
                    .putExtra("playing", playing);
                if (Build.VERSION.SDK_INT >= 26) getContext().startForegroundService(i);
                else getContext().startService(i);
            }
        } catch (Throwable t) {
            android.util.Log.e("YukiAudio", "start failed", t);
            YukiAudioService.pending.remove(call);
            call.reject("media start failed: " + t);
        }
    }

    @PluginMethod
    public void stop(PluginCall call) {
        try {
            getContext().stopService(new Intent(getContext(), YukiAudioService.class));
            call.resolve();
        } catch (Throwable t) {
            android.util.Log.e("YukiAudio", "stop failed", t);
            call.reject("media stop failed: " + t);
        }
    }
}
'''.replace('__PKG__', PKG)

open(svc, 'w', encoding='utf-8').write(SERVICE)
open(plg, 'w', encoding='utf-8').write(PLUGIN)
print('media.py: media notification with controls installed for', PKG)
