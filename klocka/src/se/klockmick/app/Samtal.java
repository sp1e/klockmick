package se.klockmick.app;

import android.content.Context;

import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;

/** Ärendet med HK-47: det han hörde, väntan, svaret och rösten. Används bara på skärmens tråd. */
final class Samtal {
    interface Vard {
        boolean skicka(int typ, byte[] data);

        /** Ett nytt läge eller en ändring i rösten. nyttSvar är sant när svaret eller felet just kom. */
        void samtalAndrat(boolean nyttSvar);
    }

    static final int TOM = 0, HORDE = 1, VANTAR = 2, SVAR = 3, FEL = 4;
    private static final int HORDE_BILD = 5;   // som HORDE, och en bild av datorns skärm följer med

    private final Vard vard;
    private final Rost rost;
    private int nr, slag = TOM;
    private String text = "";
    private boolean olast, medBild;

    Samtal(Context c, Vard vard) {
        this.vard = vard;
        rost = new Rost(c, () -> vard.samtalAndrat(false));
    }

    int slag() {
        return slag;
    }

    String text() {
        return text;
    }

    boolean harText() {
        return slag == HORDE || slag == SVAR || slag == FEL;
    }

    /** Frågan som väntar på ett ja skickas tillsammans med en bild av datorns skärm. */
    boolean medBild() {
        return medBild;
    }

    boolean olast() {
        return olast;
    }

    boolean later() {
        return rost.spelar() || rost.vantar();
    }

    /** Datorn arbetar med något som klockan vill ha. */
    boolean pagar() {
        return slag == VANTAR || rost.vantar();
    }

    // ---- från datorn
    void nyText(ByteBuffer b) {
        int typ = b.get(), nyttSlag = typ == HORDE_BILD ? HORDE : typ, nyttNr = b.getShort() & 0xFFFF;
        String nyText = StandardCharsets.UTF_8.decode(b).toString();
        if (nyttSlag == slag && nyttNr == nr && nyText.equals(text)) return;   // klockan har anslutit på nytt
        rost.tom();
        medBild = typ == HORDE_BILD;
        slag = nyttSlag;
        nr = nyttNr;
        text = nyText;
        olast = slag == SVAR || slag == FEL;
        vard.samtalAndrat(olast);
    }

    void nyttLjud(ByteBuffer b) {
        boolean ratt = (b.getShort() & 0xFFFF) == nr, sist = b.get() != 0;
        byte[] mp3 = new byte[b.remaining()];
        b.get(mp3);
        if (ratt && slag == SVAR) rost.bit(mp3, sist);
    }

    // ---- från knapparna

    /** Svaret visas för första gången. */
    void last() {
        if (!olast) return;
        olast = false;
        if (slag == SVAR && rost.farLata()) tala();
    }

    /** Skickar det HK-47 hörde. Falskt utan kontakt med datorn. */
    boolean skicka() {
        if (!vard.skicka(Lank.HK_SKICKA, nummer())) return false;
        slag = VANTAR;
        text = "";
        vard.samtalAndrat(false);
        return true;
    }

    void kasta() {
        vard.skicka(Lank.HK_KASTA, nummer());   // utan kontakt visas texten igen nästa gång
        slag = TOM;
        text = "";
        olast = false;
        rost.tom();
    }

    /** Högtalarknappen: tystar rösten eller spelar den från början. Falskt utan kontakt med datorn. */
    boolean hogtalare() {
        if (!later()) return tala();
        rost.tyst();
        return true;
    }

    private boolean tala() {
        if (!rost.finns() && !rost.hamtas()) {
            rost.tom();
            if (!vard.skicka(Lank.HK_TALA, nummer())) return false;
            rost.hamta();
        }
        rost.spela();
        return true;
    }

    void franskild() {
        rost.franskild();
    }

    void stang() {
        rost.tom();
    }

    private byte[] nummer() {
        return new byte[]{(byte) (nr >> 8), (byte) nr};
    }
}
