package se.klockmick.app;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.hardware.display.DisplayManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.VibrationEffect;
import android.os.VibratorManager;
import android.provider.Settings;
import android.util.Log;
import android.view.Display;
import android.view.MotionEvent;
import android.view.WindowManager;

/** Enda skärmen: håll in knappen, prata, släpp. Mikrofonen är bara öppen medan knappen hålls. */
public class Skarm extends Activity implements Lank.Lyssnare {
    private static final long HALL_MS = 180;        // kortare tryck räknas som en råkad beröring
    private static final long KOD_HALL_MS = 1000;   // koden går inte att visa igen, så den tas bort först efter ett långt tryck
    private static final long KOD_TAND_MS = 300000; // så länge hålls skärmen tänd medan koden skrivs in på datorn
    private static final long SVAR_MS = 15000;
    private static final long KVAR_MS = 5000;       // så länge hålls kontakten när skärmen har släckts

    private final Handler h = new Handler(Looper.getMainLooper());
    private Vy vy;
    private Lank lank;
    private Minne minne;
    private DisplayManager skarmar;
    private PowerManager.WakeLock vaken;   // klockan får inte somna innan wifi har släppts
    private Inspelning inspelning;
    private int lage = Lank.AV;
    private boolean vantarSvar, tidsgrans, mikOppen, fragat, aktiv, framme, kodTand;
    private String besked = "";
    private boolean beskedFel;

    private final Runnable borja = this::borja;
    private final Runnable kopplaFran = this::kopplaFran;
    private final Runnable kodInskriven = this::kodInskriven;
    private final Runnable slackKod = () -> {
        kodTand = false;
        rita();
    };
    private final DisplayManager.DisplayListener skarmLyssnare = new DisplayManager.DisplayListener() {
        @Override public void onDisplayChanged(int id) {
            uppdatera();
        }

        @Override public void onDisplayAdded(int id) {}

        @Override public void onDisplayRemoved(int id) {}
    };
    private final Runnable rensaBesked = () -> {
        besked = "";
        rita();
    };
    private final Runnable ingetSvar = () -> {
        vantarSvar = false;
        visa("Datorn svarade inte", true);
    };

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        vy = new Vy(this);
        vy.setOnTouchListener((v, e) -> tryck(e));
        setContentView(vy);
        lank = new Lank(getApplicationContext(), this);
        minne = new Minne(this);
        vaken = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "klockmick:frankoppling");
        vaken.setReferenceCounted(false);
        skarmar = getSystemService(DisplayManager.class);
        skarmar.registerDisplayListener(skarmLyssnare, h);
    }

    @Override
    protected void onResume() {
        super.onResume();
        aktiv = true;
        uppdatera();
        if (framme) anslut();   // även när en ny parkoppling kom medan appen var öppen
    }

    @Override
    protected void onPause() {
        aktiv = false;
        uppdatera();
        super.onPause();
    }

    /** Framme = appen visas på en tänd skärm. I klockans viloläge kan appen ligga kvar överst med nedtonad skärm. */
    private void uppdatera() {
        int s = getDisplay() == null ? Display.STATE_UNKNOWN : getDisplay().getState();
        boolean nu = aktiv && s != Display.STATE_OFF && s != Display.STATE_DOZE && s != Display.STATE_DOZE_SUSPEND
                && s != Display.STATE_ON_SUSPEND;
        if (nu == framme) return;
        framme = nu;
        if (nu) {
            h.removeCallbacks(kopplaFran);
            vaken.release();
            anslut();
        } else {
            slapp();
            vaken.acquire(KVAR_MS + 1000);
            h.postDelayed(kopplaFran, KVAR_MS);
        }
    }

    private void anslut() {
        if (!minne.kod().isEmpty()) {
            lank.stoppa();   // parkopplingen är inte bekräftad på datorn ännu
            kodTand = true;
            h.removeCallbacks(slackKod);
            h.postDelayed(slackKod, KOD_TAND_MS);
        } else if (harMik()) {
            lank.starta();
        } else if (!fragat) {
            fragat = true;
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 1);
        }
        rita();
    }

    private void kopplaFran() {
        lank.stoppa();
        vaken.release();
    }

    @Override
    protected void onDestroy() {
        slapp();
        h.removeCallbacksAndMessages(null);
        skarmar.unregisterDisplayListener(skarmLyssnare);
        kopplaFran();
        super.onDestroy();
    }

    private boolean harMik() {
        return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
    }

    private boolean tryck(MotionEvent e) {
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                if (!minne.kod().isEmpty()) {
                    h.postDelayed(kodInskriven, KOD_HALL_MS);
                    return true;
                }
                if (!vy.traff(e.getX(), e.getY())) return false;
                if (!harMik()) {
                    oppnaBehorigheter();
                } else if (lage == Lank.ANSLUTEN && !vantarSvar && inspelning == null) {
                    vy.hallen(true);
                    h.postDelayed(borja, HALL_MS);
                }
                return true;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_POINTER_UP:   // handen kan fortfarande nudda skärmen när fingret släpper
            case MotionEvent.ACTION_CANCEL:
                if (e.getActionMasked() == MotionEvent.ACTION_CANCEL) Log.i("Klockmick", "systemet avbröt trycket");
                slapp();
                return true;
            default:
                return true;
        }
    }

    private void kodInskriven() {
        if (!framme) return;
        minne.glomKod();
        vibrera(30);
        anslut();
    }

    private void oppnaBehorigheter() {
        if (shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO)) {
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 1);
        } else {
            startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.fromParts("package", getPackageName(), null)));
        }
    }

    private void borja() {
        Lank.Session s = lank.session();
        if (!framme || s == null || inspelning != null || vantarSvar) return;
        h.removeCallbacks(rensaBesked);
        besked = "";
        inspelning = new Inspelning(s, new Inspelning.Lyssnare() {
            @Override public void mikrofonOppen() {
                h.post(() -> {
                    mikOppen = inspelning != null;
                    vibrera(30);
                    rita();
                });
            }

            @Override public void niva(float n) {
                h.post(() -> vy.niva(n));
            }

            @Override public void slut(int utfall) {
                h.post(() -> inspelningSlut(utfall));
            }
        });
        mikOppen = false;
        inspelning.start();
        rita();
    }

    private void slapp() {
        h.removeCallbacks(borja);
        h.removeCallbacks(kodInskriven);
        vy.hallen(false);
        if (inspelning != null) inspelning.slapp();
    }

    private void inspelningSlut(int utfall) {
        inspelning = null;
        tidsgrans = utfall == Inspelning.TIDSGRANS;
        if (utfall == Inspelning.MIKROFONFEL) {
            visa("Mikrofonen är upptagen", true);
        } else if (utfall == Inspelning.AVBRUTEN || !besked.isEmpty()) {
            rita();   // inget skickades, eller så datorn redan svarat, till exempel att den är låst
        } else if (utfall == Inspelning.BRUTEN) {
            visa("Kontakten bröts", true);
        } else {
            vantarSvar = true;
            h.postDelayed(ingetSvar, SVAR_MS);
            rita();
        }
    }

    // ---- från Lank, på dess tråd

    @Override
    public void lage(int nytt) {
        h.post(() -> {
            lage = nytt;
            if (nytt != Lank.ANSLUTEN) {
                slapp();
                if (vantarSvar) {
                    h.removeCallbacks(ingetSvar);
                    vantarSvar = false;
                    visa("Kontakten bröts", true);
                }
            }
            rita();
        });
    }

    @Override
    public void resultat(int kod) {
        h.post(() -> {
            h.removeCallbacks(ingetSvar);
            vantarSvar = false;
            slapp();   // datorn kan avbryta medan knappen fortfarande hålls
            int k = kod == 0 && tidsgrans ? 5 : kod;
            tidsgrans = false;
            visa(text(k), k != 0);
        });
    }

    private static String grupp(String kod, int i) {
        return kod.substring(i, i + 4) + " " + kod.substring(i + 4, i + 8);
    }

    private static String text(int kod) {
        switch (kod) {
            case 0: return "Skickat";
            case 1: return "Datorn är låst";
            case 2: return "Ljudkabeln saknas";
            case 3: return "Wispr är inte igång";
            case 4: return "Datorn är upptagen";
            case 5: return "Tidsgränsen nådd";
            case 6: return "Kontakten bröts";
            default: return "Fel på datorn";
        }
    }

    private void visa(String text, boolean fel) {
        besked = text;
        beskedFel = fel;
        h.removeCallbacks(rensaBesked);
        h.postDelayed(rensaBesked, fel ? 4000 : 1500);
        if (framme) vibrera(fel ? 250 : 20);
        rita();
    }

    private void vibrera(long ms) {
        getSystemService(VibratorManager.class).getDefaultVibrator()
                .vibrate(VibrationEffect.createOneShot(ms, VibrationEffect.DEFAULT_AMPLITUDE));
    }

    private void rita() {
        boolean talar = inspelning != null;
        String kod = minne.kod();
        if (talar || vantarSvar || (kodTand && !kod.isEmpty())) {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        } else {
            getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }
        if (!kod.isEmpty()) {
            vy.visaKod(grupp(kod, 0), grupp(kod, 8));
        } else if (!harMik()) {
            vy.visa(Vy.GRA, "Mikrofonen är av", "Tryck för att tillåta", false);
        } else if (talar && !mikOppen) {
            vy.visa(Vy.GUL, "Vänta ...", "", false);
        } else if (talar) {
            vy.visa(Vy.ROD, "Lyssnar", "Släpp när du är klar", true);
        } else if (!besked.isEmpty()) {
            vy.visa(beskedFel ? Vy.ROD : Vy.GRON, besked, "", false);
        } else if (vantarSvar) {
            vy.visa(Vy.GUL, "Skriver ...", "", false);
        } else if (lage == Lank.ANSLUTEN) {
            vy.visa(Vy.TEAL, "Håll in och prata", "", false);
        } else if (lage == Lank.EJ_PARKOPPLAD) {
            vy.visa(Vy.GUL, "Inte parkopplad", "Installera från datorn", false);
        } else if (lage == Lank.INGET_WIFI) {
            vy.visa(Vy.GRA, "Startar wifi ...", "", false);
        } else {
            vy.visa(Vy.GRA, "Söker datorn ...", "", false);
        }
    }
}
