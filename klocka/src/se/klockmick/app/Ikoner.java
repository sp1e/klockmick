package se.klockmick.app;

import android.graphics.Canvas;
import android.graphics.Paint;

/** Ikonerna, ritade med streck så att de är skarpa i alla storlekar. */
final class Ikoner {
    /** De sex första är också klockans lägen, i samma ordning som i bågen. De fyra första tar emot tal. */
    static final int DIKTERA = 0, SKARMEN = 1, ANTECKNA = 2, HK = 3, MIKROFON_AV = 4, KNAPPAR = 5, BOCK = 6,
            KRYSS = 7, HOGTALARE = 8, STOPP = 9;

    private static final Paint LINJE = new Paint(Paint.ANTI_ALIAS_FLAG), FYLL = new Paint(Paint.ANTI_ALIAS_FLAG);

    static {
        LINJE.setStyle(Paint.Style.STROKE);
        LINJE.setStrokeCap(Paint.Cap.ROUND);
        LINJE.setStrokeJoin(Paint.Join.ROUND);
    }

    private Ikoner() {}

    /** Ritar ikonen runt (x, y). s är halva ikonens höjd. */
    static void rita(Canvas c, int ikon, float x, float y, float s, int farg) {
        LINJE.setColor(farg);
        LINJE.setStrokeWidth(s * 0.17f);
        FYLL.setColor(farg);
        switch (ikon) {
            case SKARMEN: skarm(c, x, y, s); break;
            case ANTECKNA: anteckning(c, x, y, s); break;
            case HK: droid(c, x, y, s); break;
            case KNAPPAR: rutor(c, x, y, s); break;
            case MIKROFON_AV:
                mikrofon(c, x, y, s);
                c.drawLine(x - s * 0.75f, y - s * 0.8f, x + s * 0.75f, y + s * 0.8f, LINJE);
                break;
            case BOCK:
                c.drawLine(x - s * 0.7f, y + s * 0.05f, x - s * 0.15f, y + s * 0.6f, LINJE);
                c.drawLine(x - s * 0.15f, y + s * 0.6f, x + s * 0.75f, y - s * 0.5f, LINJE);
                break;
            case KRYSS:
                c.drawLine(x - s * 0.6f, y - s * 0.6f, x + s * 0.6f, y + s * 0.6f, LINJE);
                c.drawLine(x - s * 0.6f, y + s * 0.6f, x + s * 0.6f, y - s * 0.6f, LINJE);
                break;
            case HOGTALARE: hogtalare(c, x, y, s); break;
            case STOPP:
                c.drawRoundRect(x - s * 0.6f, y - s * 0.6f, x + s * 0.6f, y + s * 0.6f, s * 0.15f, s * 0.15f, FYLL);
                break;
            default: mikrofon(c, x, y, s);
        }
    }

    private static void mikrofon(Canvas c, float x, float y, float s) {
        float b = s * 0.32f, a = s * 0.64f;
        c.drawRoundRect(x - b, y - s, x + b, y + s * 0.3f, b, b, FYLL);
        c.drawArc(x - a, y - a - s * 0.05f, x + a, y + a - s * 0.05f, 0, 180, false, LINJE);
        c.drawLine(x, y + a - s * 0.05f, x, y + s * 0.95f, LINJE);
    }

    private static void skarm(Canvas c, float x, float y, float s) {
        c.drawRoundRect(x - s * 0.95f, y - s * 0.75f, x + s * 0.95f, y + s * 0.4f, s * 0.15f, s * 0.15f, LINJE);
        c.drawLine(x, y + s * 0.4f, x, y + s * 0.8f, LINJE);
        c.drawLine(x - s * 0.45f, y + s * 0.8f, x + s * 0.45f, y + s * 0.8f, LINJE);
    }

    private static void anteckning(Canvas c, float x, float y, float s) {
        c.drawRoundRect(x - s * 0.7f, y - s * 0.9f, x + s * 0.7f, y + s * 0.9f, s * 0.15f, s * 0.15f, LINJE);
        for (int i = -1; i <= 1; i++) {
            c.drawLine(x - s * 0.35f, y + i * s * 0.42f, x + s * (i == 1 ? 0.05f : 0.35f), y + i * s * 0.42f, LINJE);
        }
    }

    private static void droid(Canvas c, float x, float y, float s) {
        c.drawRoundRect(x - s * 0.8f, y - s * 0.5f, x + s * 0.8f, y + s * 0.75f, s * 0.4f, s * 0.4f, LINJE);
        c.drawCircle(x - s * 0.33f, y + s * 0.08f, s * 0.16f, FYLL);
        c.drawCircle(x + s * 0.33f, y + s * 0.08f, s * 0.16f, FYLL);
        c.drawLine(x, y - s * 0.5f, x, y - s * 0.9f, LINJE);
    }

    private static void rutor(Canvas c, float x, float y, float s) {
        float a = s * 0.3f, d = s * 0.45f;
        for (int i = -1; i <= 1; i += 2) {
            for (int j = -1; j <= 1; j += 2) {
                c.drawRoundRect(x + i * d - a, y + j * d - a, x + i * d + a, y + j * d + a, s * 0.12f, s * 0.12f, FYLL);
            }
        }
    }

    private static void hogtalare(Canvas c, float x, float y, float s) {
        c.drawRect(x - s * 0.85f, y - s * 0.28f, x - s * 0.45f, y + s * 0.28f, FYLL);
        for (float i = 0; i <= 1; i += 0.05f) {   // konen, smal till vänster och bred till höger
            float xi = x - s * 0.45f + i * s * 0.45f, hojd = s * (0.28f + 0.42f * i);
            c.drawLine(xi, y - hojd + s * 0.05f, xi, y + hojd - s * 0.05f, LINJE);
        }
        c.drawArc(x - s * 0.25f, y - s * 0.4f, x + s * 0.5f, y + s * 0.4f, -50, 100, false, LINJE);
        c.drawArc(x - s * 0.35f, y - s * 0.75f, x + s * 0.95f, y + s * 0.75f, -50, 100, false, LINJE);
    }
}
