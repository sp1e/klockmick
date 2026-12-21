package se.klockmick.app;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.media.AudioManager;
import android.media.MediaDataSource;
import android.media.MediaPlayer;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.util.ArrayList;
import java.util.List;

/** Spelar HK-47:s röst ur minnet, del för del allteftersom delarna kommer. Används bara på skärmens tråd. */
final class Rost {
    private static final int MAX = 6 * 1024 * 1024;
    private static final long VANTA_MS = 200000;   // datorn ger HK-47 tre minuter för varje del
    private static final AudioAttributes TAL = new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build();

    private final Context c;
    private final AudioManager ljud;
    private final Runnable andrad;
    private final AudioFocusRequest fokus;
    private final List<byte[]> delar = new ArrayList<>();
    private final ByteArrayOutputStream halv = new ByteArrayOutputStream();
    private MediaPlayer spelare;
    private int nasta, storlek;
    private boolean vill, klar, hamtas;
    private final Handler h = new Handler(Looper.getMainLooper());
    private final Runnable uteblev = () -> {
        hamtas = false;
        if (spelare == null) tyst();
    };

    Rost(Context c, Runnable andrad) {
        this.c = c;
        this.andrad = andrad;
        ljud = c.getSystemService(AudioManager.class);
        fokus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK).setAudioAttributes(TAL)
                .setOnAudioFocusChangeListener(f -> {
                    if (f == AudioManager.AUDIOFOCUS_LOSS) tyst();
                }).build();
    }

    /** Får klockan låta av sig själv? På ljudlöst och vibration krävs ett tryck på högtalaren. */
    boolean farLata() {
        return ljud.getRingerMode() == AudioManager.RINGER_MODE_NORMAL;
    }

    boolean spelar() {
        return spelare != null;
    }

    /** Väntar på mer röst från datorn. */
    boolean vantar() {
        return vill && !klar;
    }

    /** Finns hela rösten här, så att den går att spela utan datorn? */
    boolean finns() {
        return klar && !delar.isEmpty();
    }

    /** Är rösten på väg från datorn? Då ska den inte beställas en gång till. */
    boolean hamtas() {
        return hamtas;
    }

    void hamta() {
        hamtas = true;
        h.postDelayed(uteblev, VANTA_MS);
    }

    void tom() {
        delar.clear();
        halv.reset();
        storlek = 0;
        klar = false;
        hamtad();
        tyst();
    }

    private void hamtad() {
        hamtas = false;
        h.removeCallbacks(uteblev);
    }

    /** Resten av rösten kommer inte. Det som redan spelas får spela klart. */
    void franskild() {
        hamtad();
        if (vantar() && spelare == null) tyst();
    }

    /** En bit av en del. En tom bit betyder att inget mer kommer. */
    void bit(byte[] b, boolean sist) {
        if (b.length == 0) {
            klar = true;
            hamtad();
            if (spelare == null) tyst();
            return;
        }
        if (hamtas) {
            h.removeCallbacks(uteblev);
            h.postDelayed(uteblev, VANTA_MS);
        }
        storlek += b.length;
        if (storlek > MAX) return;
        halv.write(b, 0, b.length);
        if (!sist) return;
        delar.add(halv.toByteArray());
        halv.reset();
        if (vill && spelare == null) spelaNasta();
    }

    void spela() {
        vill = true;
        nasta = 0;
        ljud.requestAudioFocus(fokus);
        if (spelare == null) spelaNasta();
        andrad.run();
    }

    void tyst() {
        vill = false;
        slapp();
        ljud.abandonAudioFocusRequest(fokus);
        andrad.run();
    }

    private void slapp() {
        if (spelare != null) spelare.release();
        spelare = null;
    }

    private void spelaNasta() {
        slapp();
        if (nasta >= delar.size()) {
            if (klar || !hamtas) tyst();
            return;
        }
        MediaPlayer p = new MediaPlayer();
        spelare = p;
        p.setAudioAttributes(TAL);
        p.setWakeMode(c, PowerManager.PARTIAL_WAKE_LOCK);   // svaret ska höras klart fast armen har sänkts
        p.setOnPreparedListener(MediaPlayer::start);
        p.setOnCompletionListener(this::vidare);
        p.setOnErrorListener((x, vad, extra) -> {
            Log.w("Klockmick", "rösten: " + vad + " " + extra);
            vidare(x);
            return true;
        });
        try {
            p.setDataSource(new Minnesljud(delar.get(nasta++)));
            p.prepareAsync();
            andrad.run();
        } catch (IllegalStateException e) {
            Log.w("Klockmick", "rösten: " + e.getClass().getSimpleName());
            tyst();
        }
    }

    private void vidare(MediaPlayer p) {
        if (p == spelare) spelaNasta();
    }

    private static final class Minnesljud extends MediaDataSource {
        private final byte[] data;

        Minnesljud(byte[] data) {
            this.data = data;
        }

        @Override public int readAt(long plats, byte[] ut, int fran, int antal) {
            if (plats >= data.length) return -1;
            int n = Math.min(antal, data.length - (int) plats);
            System.arraycopy(data, (int) plats, ut, fran, n);
            return n;
        }

        @Override public long getSize() {
            return data.length;
        }

        @Override public void close() {}
    }
}
