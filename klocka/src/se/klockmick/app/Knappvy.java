package se.klockmick.app;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;

import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;

/** De egna knapparna: upp till sex rutor i två kolumner ovanför bågen. Vad en knapp gör vet bara datorn. */
final class Knappvy extends ViewGroup {
    interface Lyssnare {
        /** Knappens nummer, eller BYTT när knapparna byttes medan fingret låg på skärmen. */
        void tryckt(int nr);
    }

    static final int BYTT = -1;
    static final int MAX = 6, MAX_BYTE = 2 + MAX * 41;   // listans nummer, antalet och namnen, se knappar.py
    private static final int BOTTEN = 0xFF1C1C1E, VITT = 0xFFFFFFFF, SVART = 0xFF000000;

    /** En knapp: en rundad ruta med namnet. Texten krymper när den inte får plats. */
    private static final class Ruta extends View {
        private final Paint fyll = new Paint(Paint.ANTI_ALIAS_FLAG), text = new Paint(Paint.ANTI_ALIAS_FLAG);
        private String namn = "";
        private int botten = BOTTEN, farg = VITT;

        Ruta(Context c) {
            super(c);
            setClickable(true);
            text.setTextAlign(Paint.Align.CENTER);
            text.setTypeface(Typeface.DEFAULT_BOLD);
        }

        void namn(String nytt) {
            namn = nytt;
            setContentDescription(nytt);
            invalidate();
        }

        void farga(int nyBotten, int nyFarg) {
            if (nyBotten == botten && nyFarg == farg) return;
            botten = nyBotten;
            farg = nyFarg;
            invalidate();
        }

        @Override
        protected void drawableStateChanged() {
            super.drawableStateChanged();
            setAlpha(isPressed() ? 0.5f : 1f);
        }

        @Override
        protected void onDraw(Canvas c) {
            float w = getWidth(), h = getHeight(), r = h * 0.3f, plats = w * 0.86f;
            fyll.setColor(botten);
            c.drawRoundRect(0, 0, w, h, r, r, fyll);
            text.setColor(farg);
            text.setTextSize(h * 0.36f);
            float bredd = text.measureText(namn);
            if (bredd > plats) text.setTextSize(h * 0.36f * plats / bredd);
            c.drawText(namn, w / 2f, h / 2f - (text.descent() + text.ascent()) / 2f, text);
        }
    }

    private final Ruta[] rutor = new Ruta[MAX];
    private int antal, byten, bytenVidNed = -1;   // hur många gånger knapparna har bytts, nu och när fingret sattes ned

    Knappvy(Context c) {
        super(c);
        for (int i = 0; i < MAX; i++) {
            rutor[i] = new Ruta(c);
            rutor[i].setVisibility(View.GONE);
            addView(rutor[i]);
        }
    }

    void lyssna(Lyssnare l) {
        for (int i = 0; i < MAX; i++) {
            final int nr = i;
            rutor[i].setOnClickListener(v -> {
                boolean samma = bytenVidNed < 0 || bytenVidNed == byten;   // -1: ett klick utan finger, från TalkBack
                bytenVidNed = -1;
                l.tryckt(samma ? nr : BYTT);
            });
        }
    }

    @Override
    public boolean onInterceptTouchEvent(MotionEvent e) {
        if (e.getActionMasked() == MotionEvent.ACTION_DOWN) bytenVidNed = byten;
        return false;
    }

    /** Namnen ur datorns meddelande: antalet, och sedan längd och text för varje knapp. Tomt när det inte stämmer. */
    static String[] tolka(ByteBuffer b) {
        int n = b.get() & 255;
        String[] namn = new String[Math.min(n, MAX)];
        for (int i = 0; i < namn.length; i++) {
            int langd = b.hasRemaining() ? b.get() & 255 : -1;
            if (langd < 1 || langd > b.remaining()) return new String[0];
            namn[i] = new String(b.array(), b.arrayOffset() + b.position(), langd, StandardCharsets.UTF_8);
            b.position(b.position() + langd);
        }
        return n > MAX || b.hasRemaining() ? new String[0] : namn;
    }

    void visa(String[] namn) {
        antal = namn.length;
        byten++;
        for (int i = 0; i < MAX; i++) {
            rutor[i].setVisibility(i < antal ? View.VISIBLE : View.GONE);
            if (i < antal) rutor[i].namn(namn[i]);
        }
        requestLayout();
    }

    /** Färgar knapparna: gul medan datorn arbetar och grön en kort stund när den är klar. */
    void markera(int vantar, int klar) {
        for (int i = 0; i < antal; i++) {
            rutor[i].farga(i == klar ? Vy.GRON : i == vantar ? Vy.GUL : BOTTEN, i == klar || i == vantar ? SVART : VITT);
        }
    }

    @Override
    protected void onMeasure(int bredd, int hojd) {
        int w = MeasureSpec.getSize(bredd), h = MeasureSpec.getSize(hojd), m = Math.min(w, h);
        setMeasuredDimension(w, h);
        for (Ruta r : rutor) r.measure(Textvy.exakt(Math.round(m * 0.29f)), Textvy.exakt(Math.round(m * 0.14f)));
    }

    @Override
    protected void onLayout(boolean andrad, int v, int o, int h, int n) {
        int w = h - v, hojd = n - o, m = Math.min(w, hojd), glapp = Math.round(m * 0.02f);
        int bw = rutor[0].getMeasuredWidth(), bh = rutor[0].getMeasuredHeight(), rader = (antal + 1) / 2;
        int topp = Math.round(hojd / 2f - m * 0.12f) - (rader * bh + (rader - 1) * glapp) / 2;
        for (int i = 0; i < antal; i++) {
            boolean ensam = i == antal - 1 && antal % 2 == 1;   // den sista i en udda mängd står i mitten
            int x = ensam ? (w - bw) / 2 : i % 2 == 0 ? (w - glapp) / 2 - bw : (w + glapp) / 2;
            int y = topp + i / 2 * (bh + glapp);
            rutor[i].layout(x, y, x + bw, y + bh);
        }
    }
}
