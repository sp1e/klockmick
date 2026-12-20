package se.klockmick.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.util.Base64;
import android.util.Log;

import java.io.ByteArrayInputStream;
import java.security.cert.CertificateFactory;

/**
 * Nyckelbytet vid installationen. Datorn skickar sitt certifikat via adb och får klockans tillbaka.
 * Manifestet kräver behörigheten DUMP av avsändaren, så andra appar på klockan kan inte anropa det.
 */
public class Parkoppling extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent i) {
        try {
            byte[] cert = Base64.decode(text(i, "cert"), Base64.NO_WRAP);
            CertificateFactory.getInstance("X.509").generateCertificate(new ByteArrayInputStream(cert));
            byte[] sok = hex(text(i, "sok"));
            String ip = text(i, "ip");
            int port = i.getIntExtra("port", 0);
            if (Adress.ipv4(ip) == null || port < 1024 || port > 65534) {
                throw new IllegalArgumentException("fel format");
            }
            byte[] egen = Nycklar.skapa();
            if (!new Minne(c).parkoppla(cert, sok, ip, port, Nycklar.parkod(cert, egen, sok))) {
                throw new IllegalStateException("gick inte att spara");
            }
            setResult(1, Base64.encodeToString(egen, Base64.NO_WRAP), null);
        } catch (Exception e) {
            Log.w("Klockmick", "parkoppling", e);
            setResult(0, "fel: " + e.getClass().getSimpleName(), null);
        }
    }

    private static String text(Intent i, String namn) {
        String s = i.getStringExtra(namn);
        if (s == null || s.length() > 4096) throw new IllegalArgumentException(namn + " saknas");
        return s;
    }

    private static byte[] hex(String s) {
        if (!s.matches("[0-9a-f]{64}")) throw new IllegalArgumentException("fel nyckel");
        byte[] b = new byte[32];
        for (int i = 0; i < 32; i++) b[i] = (byte) Integer.parseInt(s.substring(2 * i, 2 * i + 2), 16);
        return b;
    }
}
