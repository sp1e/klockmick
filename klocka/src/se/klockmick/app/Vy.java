package se.klockmick.app;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.view.View;

import java.util.List;

/** Ritar knappen och beskedet under den. */
final class Vy extends View {
    static final int TEAL = 0xFF2DD4BF, ROD = 0xFFFF453A, GUL = 0xFFFFB020, GRON = 0xFF32D74B, GRA = 0xFF8E8E93;

    private final Paint fyll = new Paint(Paint.ANTI_ALIAS_FLAG), linje = new Paint(Paint.ANTI_ALIAS_FLAG),
            rubrik = new Paint(Paint.ANTI_ALIAS_FLAG), rad = new Paint(Paint.ANTI_ALIAS_FLAG);
    private String text = "", under = "";
    private int farg = GRA;
    private boolean talar, hallen, visarKod;
    private float niva, cx, cy, r;

    Vy(Context c) {
        super(c);
        setBackgroundColor(Color.BLACK);
        linje.setStyle(Paint.Style.STROKE);
        linje.setStrokeCap(Paint.Cap.ROUND);
        rubrik.setTextAlign(Paint.Align.CENTER);
        rubrik.setTypeface(Typeface.DEFAULT_BOLD);
        rubrik.setColor(Color.WHITE);
        rad.setTextAlign(Paint.Align.CENTER);
        rad.setColor(GRA);
    }

    void visa(int farg, String text, String under, boolean talar) {
        this.farg = farg;
        this.text = text;
        this.under = under;
        this.talar = talar;
        this.visarKod = false;
        setContentDescription(under.isEmpty() ? text : text + ". " + under);
        invalidate();
    }

    /** Koden vid parkopplingen: två stora rader i stället för knappen. */
    void visaKod(String rad1, String rad2) {
        visa(GUL, rad1, rad2, false);
        visarKod = true;
    }

    void niva(float n) {
        niva = n;
        if (talar) invalidate();
    }

    /** Medan knappen hålls ska en glidande tumme inte tolkas som svepet som stänger appen. */
    void hallen(boolean ja) {
        hallen = ja;
        setSystemGestureExclusionRects(ja ? List.of(new Rect(0, 0, getWidth(), getHeight())) : List.of());
        if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(ja);
    }

    @Override
    public boolean canScrollHorizontally(int riktning) {
        return hallen;
    }

    boolean traff(float x, float y) {
        return Math.hypot(x - cx, y - cy) <= r * 1.35f;
    }

    @Override
    protected void onSizeChanged(int w, int h, int ow, int oh) {
        float m = Math.min(w, h);
        cx = w / 2f;
        cy = h / 2f - m * 0.08f;
        r = m * 0.24f;
        rubrik.setTextSize(m * 0.075f);
        rad.setTextSize(m * 0.055f);
    }

    @Override
    protected void onDraw(Canvas c) {
        if (visarKod) {
            ritaKod(c);
            return;
        }
        if (talar) {
            fyll.setColor(farg);
            fyll.setAlpha(70);
            c.drawCircle(cx, cy, r * (1.08f + 0.3f * niva), fyll);
        }
        fyll.setColor(talar ? farg : 0xFF1C1C1E);
        c.drawCircle(cx, cy, r, fyll);
        linje.setColor(farg);
        linje.setStrokeWidth(r * 0.08f);
        c.drawCircle(cx, cy, r, linje);
        ritaMikrofon(c);
        c.drawText(text, cx, cy + r * 1.62f, rubrik);
        if (!under.isEmpty()) c.drawText(under, cx, cy + r * 1.95f, rad);
    }

    private void ritaKod(Canvas c) {
        float s = rubrik.getTextSize();
        rubrik.setTextSize(s * 1.6f);
        c.drawText(text, cx, cy - s * 0.4f, rubrik);
        c.drawText(under, cx, cy + s * 1.5f, rubrik);
        rubrik.setTextSize(s);
        c.drawText("Inskriven på datorn?", cx, cy + s * 3.3f, rad);
        c.drawText("Håll in skärmen", cx, cy + s * 4.3f, rad);
    }

    private void ritaMikrofon(Canvas c) {
        float b = r * 0.16f, a = r * 0.32f, ay = cy + r * 0.02f;
        fyll.setColor(Color.WHITE);
        c.drawRoundRect(cx - b, cy - r * 0.45f, cx + b, cy + r * 0.2f, b, b, fyll);
        linje.setColor(Color.WHITE);
        linje.setStrokeWidth(r * 0.07f);
        c.drawArc(cx - a, ay - a, cx + a, ay + a, 0, 180, false, linje);
        c.drawLine(cx, ay + a, cx, ay + a + r * 0.14f, linje);
    }
}
