package se.klockmick.app;

import android.content.Context;
import android.graphics.Typeface;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** Text som går att rulla, med två runda knappar under: det HK-47 hörde, hans svar och frågan om en ny version. */
final class Textvy extends ViewGroup {
    final Rund vanster, hoger;
    private final ScrollView rulle;
    private final LinearLayout innehall;
    private final TextView titel, text;

    Textvy(Context c) {
        super(c);
        setBackgroundColor(0xFF000000);
        titel = new TextView(c);
        titel.setTextColor(Vy.TEAL);
        titel.setTypeface(Typeface.DEFAULT_BOLD);
        titel.setGravity(Gravity.CENTER);
        text = new TextView(c);
        text.setTextColor(0xFFFFFFFF);
        text.setGravity(Gravity.CENTER_HORIZONTAL);
        innehall = new LinearLayout(c);
        innehall.setOrientation(LinearLayout.VERTICAL);
        innehall.addView(titel, new LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT));
        innehall.addView(text, new LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT));
        rulle = new ScrollView(c);
        rulle.setVerticalFadingEdgeEnabled(true);
        rulle.addView(innehall);
        vanster = new Rund(c);
        hoger = new Rund(c);
        addView(rulle);
        addView(vanster);
        addView(hoger);
    }

    /** Ny text börjar alltid uppifrån. Samma text igen behåller läget, så att läsningen inte hoppar. */
    void visa(String nyTitel, String nyText) {
        if (nyTitel.contentEquals(titel.getText()) && nyText.contentEquals(text.getText())) return;
        titel.setText(nyTitel);
        text.setText(nyText);
        rulle.scrollTo(0, 0);
    }

    void rulla(float steg) {
        rulle.scrollBy(0, Math.round(steg));
    }

    @Override
    protected void onMeasure(int bredd, int hojd) {
        int w = MeasureSpec.getSize(bredd), h = MeasureSpec.getSize(hojd), m = Math.min(w, h);
        setMeasuredDimension(w, h);
        titel.setTextSize(TypedValue.COMPLEX_UNIT_PX, m * 0.052f);
        text.setTextSize(TypedValue.COMPLEX_UNIT_PX, m * 0.066f);
        innehall.setPadding(0, Math.round(m * 0.05f), 0, Math.round(m * 0.05f));
        rulle.setFadingEdgeLength(Math.round(m * 0.06f));
        rulle.measure(exakt(Math.round(m * 0.74f)), exakt(Math.round(m * 0.6f)));
        for (View v : new View[]{vanster, hoger}) v.measure(exakt(Math.round(m * 0.2f)), exakt(Math.round(m * 0.2f)));
    }

    @Override
    protected void onLayout(boolean andrad, int v, int o, int h, int n) {
        int w = h - v, hojd = n - o, m = Math.min(w, hojd), topp = (hojd - m) / 2 + Math.round(m * 0.1f);
        int x = (w - rulle.getMeasuredWidth()) / 2, s = vanster.getMeasuredWidth();
        rulle.layout(x, topp, x + rulle.getMeasuredWidth(), topp + rulle.getMeasuredHeight());
        int y = (hojd - m) / 2 + Math.round(m * 0.73f), avstand = Math.round(m * 0.13f);
        vanster.layout(w / 2 - avstand - s / 2, y, w / 2 - avstand + s / 2, y + s);
        hoger.layout(w / 2 + avstand - s / 2, y, w / 2 + avstand + s / 2, y + s);
    }

    static int exakt(int px) {
        return MeasureSpec.makeMeasureSpec(px, MeasureSpec.EXACTLY);
    }
}
