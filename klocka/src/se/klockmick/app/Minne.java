package se.klockmick.app;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Base64;

/** Det klockan minns: datorns certifikat, söknyckeln och senaste adressen. Klockans egen nyckel ligger i Keystore. */
final class Minne {
    private final SharedPreferences p;

    Minne(Context c) {
        p = c.getSharedPreferences("klockmick", Context.MODE_PRIVATE);
    }

    /** Sant om allt hann skrivas till klockans lagring. */
    boolean parkoppla(byte[] datorCert, byte[] sokNyckel, String ip, int port, String kod) {
        return p.edit().clear().putString("cert", b64(datorCert)).putString("sok", b64(sokNyckel))
                .putString("ip", ip).putInt("port", port).putString("kod", kod).commit();
    }

    /** Koden som ska skrivas in på datorn, eller tom när den är bekräftad. */
    String kod() {
        return p.getString("kod", "");
    }

    void glomKod() {
        p.edit().remove("kod").apply();
    }

    byte[] datorCert() {
        return avkoda(p.getString("cert", null));
    }

    byte[] sokNyckel() {
        return avkoda(p.getString("sok", null));
    }

    String ip() {
        return p.getString("ip", "");
    }

    int port() {
        return p.getInt("port", 0);
    }

    /** Anropas först när datorn på adressen har bevisat sin nyckel. */
    void sparaAdress(String ip, int port) {
        p.edit().putString("ip", ip).putInt("port", port).apply();
    }

    private static String b64(byte[] b) {
        return Base64.encodeToString(b, Base64.NO_WRAP);
    }

    private static byte[] avkoda(String s) {
        return s == null ? null : Base64.decode(s, Base64.NO_WRAP);
    }
}
