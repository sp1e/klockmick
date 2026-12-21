package se.klockmick.app;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;

/** En liten rund knapp med en ikon. */
final class Rund extends View {
    private final Paint fyll = new Paint(Paint.ANTI_ALIAS_FLAG);
    private int ikon, botten, farg;
    private boolean prick;

    Rund(Context c) {
        super(c);
        setClickable(true);
    }

    void visa(int ikon, String beskrivning, int botten, int farg, boolean prick) {
        this.ikon = ikon;
        this.botten = botten;
        this.farg = farg;
        this.prick = prick;
        setContentDescription(beskrivning);
        invalidate();
    }

    @Override
    protected void drawableStateChanged() {
        super.drawableStateChanged();
        setAlpha(isPressed() ? 0.5f : 1f);
    }

    @Override
    protected void onDraw(Canvas c) {
        float x = getWidth() / 2f, y = getHeight() / 2f, r = Math.min(x, y) * 0.92f;
        fyll.setColor(botten);
        c.drawCircle(x, y, r, fyll);
        Ikoner.rita(c, ikon, x, y, r * 0.46f, farg);
        if (prick) {
            fyll.setColor(Vy.GUL);
            c.drawCircle(x + r * 0.68f, y - r * 0.68f, r * 0.24f, fyll);
        }
    }
}
