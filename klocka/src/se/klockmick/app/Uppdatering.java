package se.klockmick.app;

import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.util.Arrays;

/**
 * Hämtar en ny version av appen från datorn och låter Android installera den. Android godtar den bara om den är
 * signerad med samma nyckel som den installerade appen och inte är äldre.
 */
final class Uppdatering {
    interface Vard {
        void uppdateringAndrad(String rad);

        void uppdateringFel(String rad);

        /** Klockan kräver ett godkännande i Androids egen ruta. */
        void fragaAnvandaren(Intent i);
    }

    private static final String SVAR = "se.klockmick.app.INSTALLERAD", TAGG = "Klockmick";
    private static final int MAX = 5 * 1024 * 1024;
    private static final long BESKED_MS = 60000;   // så länge får Android på sig att svara

    private final Context c;
    private final Vard vard;
    private final Handler h = new Handler(Looper.getMainLooper());
    private int version, fylld;
    private byte[] apk, summa;
    private boolean pagar;
    private final Runnable uteblev = () -> avbryt("Inget svar");
    private final BroadcastReceiver svar = new BroadcastReceiver() {
        @Override public void onReceive(Context x, Intent i) {
            installerad(i);
        }
    };

    Uppdatering(Context c, Vard vard) {
        this.c = c;
        this.vard = vard;
        c.registerReceiver(svar, new IntentFilter(SVAR), Context.RECEIVER_NOT_EXPORTED);
    }

    void stang() {
        pagar = false;
        h.removeCallbacks(uteblev);
        c.unregisterReceiver(svar);
    }

    boolean pagar() {
        return pagar;
    }

    static int egenVersion(Context c) {
        try {
            return (int) c.getPackageManager().getPackageInfo(c.getPackageName(), 0).getLongVersionCode();
        } catch (PackageManager.NameNotFoundException e) {
            throw new IllegalStateException(e);   // den egna appen finns alltid
        }
    }

    /** Sedan ber Skarm datorn om samma version. */
    void borja(int version) {
        this.version = version;
        apk = null;
        pagar = true;
        vard.uppdateringAndrad("Hämtar ...");
    }

    /** Datorns besked om vad som kommer: version, storlek och kontrollsumma. */
    void besked(ByteBuffer b) {
        int v = b.getInt(), n = b.getInt();
        if (!pagar) return;
        if (v != version || n <= 0 || n > MAX) {
            avbryt("Finns inte längre");
            return;
        }
        summa = new byte[32];
        b.get(summa);
        apk = new byte[n];
        fylld = 0;
    }

    void bit(ByteBuffer b) {
        if (!pagar || apk == null) return;
        int n = b.remaining();
        if (fylld + n > apk.length) {
            avbryt("Fel i överföringen");
            return;
        }
        b.get(apk, fylld, n);
        fylld += n;
        vard.uppdateringAndrad(100L * fylld / apk.length + " %");
        if (fylld == apk.length) kontrollera();
    }

    void franskild() {
        if (pagar && (apk == null || fylld < apk.length)) avbryt("Kontakten bröts");
    }

    private void kontrollera() {
        byte[] data = apk;
        try {
            if (!Arrays.equals(MessageDigest.getInstance("SHA-256").digest(data), summa)) {
                avbryt("Fel i överföringen");
                return;
            }
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException(e);   // SHA-256 finns alltid
        }
        vard.uppdateringAndrad("Installerar ...");
        h.postDelayed(uteblev, BESKED_MS);
        new Thread(() -> installera(data), "klockmick-installation").start();
    }

    private void installera(byte[] data) {
        PackageInstaller pi = c.getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams p =
                new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        p.setAppPackageName(c.getPackageName());
        p.setSize(data.length);
        p.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
        try (PackageInstaller.Session s = pi.openSession(pi.createSession(p))) {
            try (OutputStream o = s.openWrite("klockmick", 0, data.length)) {
                o.write(data);
                s.fsync(o);
            }
            Intent i = new Intent(SVAR).setPackage(c.getPackageName());
            s.commit(PendingIntent.getBroadcast(c, 0, i,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_MUTABLE).getIntentSender());
        } catch (IOException | RuntimeException e) {
            Log.w(TAGG, "installation", e);
            h.post(() -> avbryt("Klockan sa nej"));
        }
    }

    private void installerad(Intent i) {
        h.removeCallbacks(uteblev);
        int status = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        Log.i(TAGG, "installation: " + status + " " + i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE));
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent fraga = i.getParcelableExtra(Intent.EXTRA_INTENT, Intent.class);
            if (fraga != null) vard.fragaAnvandaren(fraga);
        } else if (status != PackageInstaller.STATUS_SUCCESS) {
            avbryt(status == PackageInstaller.STATUS_FAILURE_ABORTED ? "Avbruten" : "Klockan sa nej");
        }
    }

    void avbryt(String rad) {
        h.removeCallbacks(uteblev);
        pagar = false;
        apk = null;
        vard.uppdateringFel(rad);
    }
}
