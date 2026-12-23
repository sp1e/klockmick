package se.klockmick.app;

import android.content.Context;
import android.view.View;
import android.view.ViewGroup;

/** Allt som syns: den stora knappen, lägena i en båge nederst, de egna knapparna och texten som kan ligga ovanpå. */
final class Yta extends ViewGroup {
    private static final String[] NAMN = {"Diktera", "Fråga om skärmen", "Anteckna", "Fråga HK-47", "Datorns mikrofon",
            "Egna knappar"};
    private static final int BOTTEN = 0xFF1C1C1E;

    final Vy vy;
    final Textvy text;
    final Knappvy knappar;
    final Rund[] lagen = new Rund[NAMN.length];
    private int antal = NAMN.length - 1;   // det sista läget finns bara när datorn har egna knappar
    private boolean synliga = true;

    Yta(Context c) {
        super(c);
        setBackgroundColor(0xFF000000);
        vy = new Vy(c);
        addView(vy);
        for (int i = 0; i < lagen.length; i++) {
            lagen[i] = new Rund(c);
            addView(lagen[i]);
        }
        knappar = new Knappvy(c);
        knappar.setVisibility(View.GONE);
        addView(knappar);
        text = new Textvy(c);
        addView(text);
    }

    void visaText(boolean ja) {
        text.setVisibility(ja ? View.VISIBLE : View.GONE);
        if (ja) {
            visaLagen(false);
            visaKnappar(false);
        }
    }

    void visaLagen(boolean ja) {
        synliga = ja;
        for (int i = 0; i < lagen.length; i++) lagen[i].setVisibility(ja && i < antal ? View.VISIBLE : View.GONE);
    }

    /** De egna knapparna tar den stora knappens plats. */
    void visaKnappar(boolean ja) {
        knappar.setVisibility(ja ? View.VISIBLE : View.GONE);
        vy.setVisibility(ja ? View.INVISIBLE : View.VISIBLE);
    }

    /** Antalet lägen i bågen: fem, eller sex när datorn har egna knappar. */
    void antal(int nytt) {
        if (nytt == antal) return;
        antal = nytt;
        visaLagen(synliga);
        requestLayout();
    }

    /** Färgar bågen: valt läge, ett oläst svar från HK-47 och en avstängd mikrofon. */
    void markera(int valt, boolean svar, boolean tyst) {
        for (int i = 0; i < lagen.length; i++) {
            boolean vald = i == valt;
            int farg = vald ? 0xFF000000 : i == Ikoner.MIKROFON_AV && tyst ? Vy.GUL : 0xFFD1D1D6;
            lagen[i].visa(i, NAMN[i], vald ? Vy.TEAL : BOTTEN, farg, i == Ikoner.HK && svar);
        }
    }

    @Override
    protected void onMeasure(int bredd, int hojd) {
        int w = MeasureSpec.getSize(bredd), h = MeasureSpec.getSize(hojd);
        int s = Math.round(Math.min(w, h) * (antal > 5 ? 0.155f : 0.165f));   // sex lägen ryms när de är lite mindre
        setMeasuredDimension(w, h);
        vy.measure(Textvy.exakt(w), Textvy.exakt(h));
        knappar.measure(Textvy.exakt(w), Textvy.exakt(h));
        text.measure(Textvy.exakt(w), Textvy.exakt(h));
        for (Rund r : lagen) r.measure(Textvy.exakt(s), Textvy.exakt(s));
    }

    @Override
    protected void onLayout(boolean andrad, int v, int o, int h, int n) {
        int w = h - v, hojd = n - o;
        vy.layout(0, 0, w, hojd);
        knappar.layout(0, 0, w, hojd);
        text.layout(0, 0, w, hojd);
        float radie = Math.min(w, hojd) * 0.395f;
        for (int i = 0; i < antal; i++) {
            double vinkel = Math.toRadians((i - (antal - 1) / 2.0) * (antal > 5 ? 22 : 25.5));
            int s = lagen[i].getMeasuredWidth(), x = (int) (w / 2f + radie * Math.sin(vinkel)) - s / 2;
            int y = (int) (hojd / 2f + radie * Math.cos(vinkel)) - s / 2;
            lagen[i].layout(x, y, x + s, y + s);
        }
    }
}
