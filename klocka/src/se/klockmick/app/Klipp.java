package se.klockmick.app;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;

/** Spelar ett fast ljud som datorn skickar vid bestämda tillfällen. Används bara på skärmens tråd. */
final class Klipp {
    private static final int MAX = 400000;   // samma gräns som datorn har, se klipp.py
    private static final AudioAttributes TAL = new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build();

    private final AudioManager ljud;
    private final ByteArrayOutputStream halv = new ByteArrayOutputStream();
    private MediaPlayer spelare;
    private boolean forStort;

    Klipp(Context c) {
        ljud = c.getSystemService(AudioManager.class);
    }

    /** En bit av ett klipp. När den sista har kommit spelas klippet, om klockan får låta just nu. */
    void bit(ByteBuffer b, boolean far) {
        boolean sist = b.get() != 0;
        if (halv.size() + b.remaining() > MAX) forStort = true;
        if (!forStort) halv.write(b.array(), b.arrayOffset() + b.position(), b.remaining());
        if (!sist) return;
        byte[] helt = halv.toByteArray();
        boolean spela = !forStort && far && helt.length > 0 && ljud.getRingerMode() == AudioManager.RINGER_MODE_NORMAL;
        halv.reset();
        forStort = false;
        if (spela) spela(helt);
    }

    void tyst() {
        if (spelare != null) spelare.release();
        spelare = null;
    }

    private void spela(byte[] data) {
        tyst();
        MediaPlayer p = new MediaPlayer();
        spelare = p;
        p.setAudioAttributes(TAL);
        p.setOnPreparedListener(MediaPlayer::start);
        p.setOnCompletionListener(this::klar);
        p.setOnErrorListener((x, vad, extra) -> {
            Log.w("Klockmick", "klippet: " + vad + " " + extra);
            klar(x);
            return true;
        });
        try {
            p.setDataSource(new Rost.Minnesljud(data));
            p.prepareAsync();
        } catch (IllegalStateException e) {
            Log.w("Klockmick", "klippet: " + e.getClass().getSimpleName());
            tyst();
        }
    }

    private void klar(MediaPlayer p) {
        if (p == spelare) tyst();
    }
}
