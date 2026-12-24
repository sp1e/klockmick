package se.klockmick.app;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.hardware.display.DisplayManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.VibrationAttributes;
import android.os.VibrationEffect;
import android.os.VibratorManager;
import android.provider.Settings;
import android.util.Log;
import android.view.Display;
import android.view.InputDevice;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowManager;

import java.nio.ByteBuffer;

/**
 * Enda skärmen: en stor knapp och fem lägen. Håll in knappen, prata, släpp. Mikrofonen är bara öppen medan knappen
 * hålls. I läget för datorns mikrofon räcker ett tryck. Har datorn egna knappar finns ett sjätte läge med dem.
 */
public class Skarm extends Activity implements Lank.Lyssnare, Samtal.Vard, Uppdatering.Vard {
    private static final int LAST = 1, MIK_FINNS = 2, MIK_HORS = 4, HK_IGANG = 8;   // datorns läge, se nav.py
    private static final int OKANT = -1;
    private static final int MED_KLIPP = 4;       // den första versionen på datorn som har fasta ljud
    private static final long OPPNAT_MS = 600;    // så länge ska ett läge vara valt innan datorn får veta det
    private static final int GRATT = 0xFF2C2C2E, VITT = 0xFFFFFFFF, SVART = 0xFF000000;
    private static final long[] TYST = {0, 40, 90, 40}, SVARAT = {0, 80, 120, 80};   // paus, vibration, paus, vibration
    private static final String[] VANTAN = {"Skriver ...", "Tolkar ...", "Antecknar ...", "Tolkar ..."};
    private static final long HALL_MS = 180;        // kortare tryck räknas som en råkad beröring
    private static final long KOD_HALL_MS = 1000;   // koden går inte att visa igen, så den tas bort först efter ett långt tryck
    private static final long KOD_TAND_MS = 300000; // så länge hålls skärmen tänd medan koden skrivs in på datorn
    private static final long SVAR_MS = 15000, TOLK_MS = 190000;   // datorn ger tolkningen tre minuter
    private static final long MIK_MS = 3000;
    private static final long KNAPP_MS = 12000;     // datorn kan behöva starta Lightshot först, och det får ta 8 s
    private static final long KLAR_MS = 500;        // så länge lyser en utförd knapp
    private static final long KVAR_MS = 5000;       // så länge hålls kontakten när skärmen har släckts
    private static final long KVAR_HK_MS = 150000;  // och så länge när HK-47 är på väg med ett svar

    private final Handler h = new Handler(Looper.getMainLooper());
    private Yta yta;
    private Vy vy;
    private Lank lank;
    private Samtal samtal;
    private Klipp klipp;
    private Uppdatering uppdatering;
    private Minne minne;
    private DisplayManager skarmar;
    private PowerManager.WakeLock vaken;   // klockan får inte somna innan wifi har släppts
    private Inspelning inspelning;
    private int lage = Lank.AV, dator = OKANT;
    private int val = Ikoner.DIKTERA, sant;   // valt läge, och det läge som det senaste talet skickades i
    private int erbjuden, avbojd, egenVersion;
    private boolean vantarSvar, svarat, tidsgrans, mikOppen, fragat, aktiv, framme, kodTand, hkTand, nyVersion;
    private Boolean mikOnskad;   // det läge klockan har bett datorns mikrofon om
    private float vridning;
    private String besked = "", beskedRad = "", uppdateringsrad = "";
    private boolean beskedFel;
    private String[] knappar = new String[0];   // namnen på de egna knapparna, som datorn skickade dem
    private int knapplista = -1;   // numret på listan som visas; -1 tills datorn har skickat en på den här kontakten
    private int trycknr, vantarPa = -1;   // det senaste trycket, och det som väntar på svar
    private int knappVantar = -1, knappKlar = -1;   // knappen som datorn arbetar med, och den som just blev utförd
    private Intent vantandeFraga;   // Androids ruta om en ny version, när den kom medan appen inte var framme

    private final Runnable borja = this::borja;
    private final Runnable oppnat = () -> {
        if (fragar(val) && erbjuden >= MED_KLIPP) skicka(Lank.OPPNAT, new byte[]{(byte) val});
    };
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
        lank.stoppa();   // ett sent svar hör till den gamla kontakten och kan inte störa nästa diktering
        anslut();
        visa("Datorn svarade inte", "", true);
    };
    private final Runnable mikUteblev = () -> {
        mikOnskad = null;
        visa("Det gick inte", "Titta på datorn", true);
    };
    private final Runnable slackHk = () -> {
        slutaVanta();
        rita();
    };
    private final Runnable knappUteblev = () -> {
        vantarPa = knappVantar = -1;
        visa("Datorn svarade inte", "", true);
    };
    private final Runnable slackKnapp = () -> {
        knappKlar = -1;
        rita();
    };

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        yta = new Yta(this);
        vy = yta.vy;
        vy.setOnTouchListener((v, e) -> tryck(e));
        for (int i = 0; i < yta.lagen.length; i++) {
            final int nytt = i;
            yta.lagen[i].setOnClickListener(v -> valj(nytt));
        }
        yta.text.vanster.setOnClickListener(v -> textVanster());
        yta.text.hoger.setOnClickListener(v -> textHoger());
        yta.knappar.lyssna(this::knapp);
        yta.visaText(false);
        setContentView(yta);
        if (b != null) val = b.getInt("val");
        if (val == Ikoner.KNAPPAR) val = Ikoner.DIKTERA;   // knapparna finns först när datorn har skickat dem
        samtal = new Samtal(getApplicationContext(), this);
        klipp = new Klipp(getApplicationContext());
        uppdatering = new Uppdatering(getApplicationContext(), this);
        egenVersion = Uppdatering.egenVersion(this);
        lank = new Lank(getApplicationContext(), this);
        minne = new Minne(this);
        vaken = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "klockmick:frankoppling");
        vaken.setReferenceCounted(false);
        skarmar = getSystemService(DisplayManager.class);
        skarmar.registerDisplayListener(skarmLyssnare, h);
    }

    @Override
    protected void onSaveInstanceState(Bundle b) {
        super.onSaveInstanceState(b);
        b.putInt("val", val);
    }

    @Override
    protected void onResume() {
        super.onResume();
        aktiv = true;
        uppdatera();
        if (framme) anslut();   // även när en ny parkoppling kom medan appen var öppen
        Intent i = vantandeFraga;
        vantandeFraga = null;
        if (i != null && uppdatering.pagar()) fragaAnvandaren(i);
    }

    @Override
    protected void onPause() {
        aktiv = false;
        klipp.tyst();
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
            samtalAndrat(false);   // tänker HK-47 fortfarande ska nätet hållas öppet när skärmen släcks igen
            anslut();
        } else {
            slapp();
            hallKontakten(samtal.pagar() ? KVAR_HK_MS : KVAR_MS);
        }
    }

    private void hallKontakten(long ms) {
        h.removeCallbacks(kopplaFran);
        vaken.acquire(ms + 1000);
        h.postDelayed(kopplaFran, ms);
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
        slutaVanta();
        lank.stoppa();
        vaken.release();
    }

    @Override
    protected void onDestroy() {
        slapp();
        samtal.stang();
        uppdatering.stang();
        h.removeCallbacksAndMessages(null);
        skarmar.unregisterDisplayListener(skarmLyssnare);
        kopplaFran();
        super.onDestroy();
    }

    private boolean harMik() {
        return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
    }

    // ---- knapparna

    private boolean redo() {
        return lage == Lank.ANSLUTEN && !vantarSvar && vantarPa < 0 && inspelning == null && !uppdatering.pagar();
    }

    private void valj(int nytt) {
        if (nytt == val || inspelning != null || vantarSvar) return;
        slapp();   // ett påbörjat tryck gällde det förra läget
        val = nytt;
        besked = "";
        h.removeCallbacks(oppnat);
        if (fragar(nytt)) h.postDelayed(oppnat, OPPNAT_MS);   // vridringen passerar lägen på väg till ett annat
        vibrera(15);
        rita();
    }

    private void slutaVanta() {
        h.removeCallbacks(slackHk);
        if (hkTand) Vantan.sluta(this);
        hkTand = false;
    }

    /** Vridringen byter läge, eller rullar texten när en sådan visas. */
    @Override
    public boolean dispatchGenericMotionEvent(MotionEvent e) {
        if (e.getAction() != MotionEvent.ACTION_SCROLL || !e.isFromSource(InputDevice.SOURCE_ROTARY_ENCODER)) {
            return super.dispatchGenericMotionEvent(e);
        }
        float steg = -e.getAxisValue(MotionEvent.AXIS_SCROLL);
        if (yta.text.getVisibility() == View.VISIBLE) {
            yta.text.rulla(steg * ViewConfiguration.get(this).getScaledVerticalScrollFactor());
            return true;
        }
        vridning += steg;
        if (Math.abs(vridning) >= 1) {
            valj(Math.max(0, Math.min(antalLagen() - 1, val + (vridning > 0 ? 1 : -1))));
            vridning = 0;
        }
        return true;
    }

    private void textVanster() {
        if (nyVersion) {
            avbojd = erbjuden;
            nyVersion = false;
        } else if (samtal.slag() == Samtal.SVAR) {
            if (!samtal.hogtalare()) ingenKontakt();
        } else {
            samtal.kasta();
        }
        rita();
    }

    private void textHoger() {
        if (nyVersion) {
            nyVersion = false;
            avbojd = erbjuden;   // misslyckas den frågar klockan igen först när appen startas om
            uppdatering.borja(erbjuden);
            if (!skicka(Lank.HAMTA, ByteBuffer.allocate(4).putInt(erbjuden).array())) uppdatering.avbryt("Ingen kontakt");
        } else if (samtal.slag() == Samtal.HORDE) {
            if (samtal.skicka()) vibrera(30);
            else ingenKontakt();
        } else {
            samtal.kasta();
        }
        rita();
    }

    private void ingenKontakt() {
        visa("Ingen kontakt", "Försök igen strax", true);
    }

    private void vaxlaMikrofonen() {
        if (!redo() || dator == OKANT || (dator & MIK_FINNS) == 0 || mikOnskad != null) return;
        boolean pa = (dator & MIK_HORS) == 0;
        if (!skicka(Lank.MIK, new byte[]{(byte) (pa ? 1 : 0)})) return;
        mikOnskad = pa;
        h.postDelayed(mikUteblev, MIK_MS);
        rita();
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
                } else if (val <= Ikoner.HK && redo()) {
                    vy.hallen(true);
                    h.postDelayed(borja, HALL_MS);
                }
                return true;
            case MotionEvent.ACTION_UP:
                if (val == Ikoner.MIKROFON_AV && harMik() && vy.traff(e.getX(), e.getY())) vaxlaMikrofonen();
                slapp();
                return true;
            case MotionEvent.ACTION_POINTER_UP:   // handen kan fortfarande nudda skärmen när fingret släpper
            case MotionEvent.ACTION_CANCEL:
                if (e.getActionMasked() == MotionEvent.ACTION_CANCEL) Log.i("Klockmick", "systemet avbröt trycket");
                slapp();
                return true;
            default:
                return true;
        }
    }

    private int antalLagen() {
        return knappar.length > 0 ? yta.lagen.length : yta.lagen.length - 1;
    }

    /**
     * En egen knapp. Klockan skickar vilken knapp i vilken lista, och visar svaret; vad knappen gör bestämmer datorn.
     * Tryckets nummer kommer tillbaka med svaret, så att ett sent svar inte hamnar på ett senare tryck.
     */
    private void knapp(int nr) {
        if (!redo() || knapplista < 0 || nr >= knappar.length) return;
        if (nr == Knappvy.BYTT) {
            knappFel(Texter.INGEN_KNAPP);
            return;
        }
        trycknr = (trycknr + 1) & 255;
        if (!skicka(Lank.KNAPP, new byte[]{(byte) nr, (byte) knapplista, (byte) trycknr})) {
            ingenKontakt();
            return;
        }
        vantarPa = trycknr;
        knappVantar = nr;
        knappKlar = -1;
        h.removeCallbacks(slackKnapp);
        h.postDelayed(knappUteblev, KNAPP_MS);
        vibrera(15);
        rita();
    }

    private void knappSvar(int tryck, int kod) {
        if (tryck != vantarPa) return;   // klockan har redan slutat vänta på det
        int nr = knappVantar;
        vantarPa = knappVantar = -1;
        h.removeCallbacks(knappUteblev);
        if (kod == Texter.KNAPP_KLAR) {
            knappKlar = nr;
            h.postDelayed(slackKnapp, KLAR_MS);
            vibrera(30);
            rita();
        } else {
            knappFel(kod);
        }
    }

    private void knappFel(int kod) {
        String[] t = Texter.resultat(kod);
        visa(t[0], t[1], true);
    }

    private void nyaKnappar(ByteBuffer b) {
        if (lage != Lank.ANSLUTEN) return;   // skickades på en kontakt som har brutits
        knapplista = b.get() & 255;
        knappar = Knappvy.tolka(b);
        knappVantar = knappKlar = -1;   // bara markeringen: ett tryck på den förra listan väntar fortfarande på svar
        yta.knappar.visa(knappar);
        yta.antal(antalLagen());
        if (val == Ikoner.KNAPPAR && knappar.length == 0) val = Ikoner.DIKTERA;
        rita();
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
        klipp.tyst();   // ett fast ljud ska inte följa med in i talet
        besked = "";
        svarat = false;
        sant = val == Ikoner.DIKTERA && datorLast() ? Ikoner.ANTECKNA : val;
        inspelning = new Inspelning(s, sant, new Inspelning.Lyssnare() {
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
            visa("Mikrofonen är upptagen", "", true);
        } else if (utfall == Inspelning.AVBRUTEN || svarat) {
            rita();   // inget skickades, eller så har datorn redan svarat, till exempel att den är låst
        } else if (utfall == Inspelning.BRUTEN) {
            visa("Kontakten bröts", "", true);
        } else {
            vantarSvar = true;
            h.postDelayed(ingetSvar, sant != Ikoner.DIKTERA ? TOLK_MS : SVAR_MS);
            rita();
        }
    }

    // ---- från Lank, på dess tråd

    @Override
    public void lage(int nytt) {
        h.post(() -> {
            lage = nytt;
            if (nytt != Lank.ANSLUTEN) tappad();
            rita();
        });
    }

    @Override
    public void resultat(int kod) {
        h.post(() -> {
            h.removeCallbacks(ingetSvar);
            vantarSvar = false;
            svarat = true;
            slapp();   // datorn kan avbryta medan knappen fortfarande hålls
            int k = kod == Texter.KLAR && tidsgrans ? Texter.TIDSGRANS : kod;
            tidsgrans = false;
            String[] t = Texter.resultat(k);
            if (k == Texter.KLAR && fragar(sant)) rita();   // texten att godkänna har redan kommit
            else visa(t[0], t[1], !Texter.lyckat(k));
        });
    }

    @Override
    public void meddelande(int typ, ByteBuffer b) {
        h.post(() -> {
            switch (typ) {
                case Lank.LAGE: datornsLage(b.get() & 255, b.getInt()); break;
                case Lank.HK_TEXT: samtal.nyText(b); break;
                case Lank.HK_LJUD: samtal.nyttLjud(b); break;
                case Lank.APP: uppdatering.besked(b); break;
                case Lank.KLIPP: klipp.bit(b, framme && inspelning == null && !samtal.later()); break;
                case Lank.KNAPPAR: nyaKnappar(b); break;
                case Lank.KNAPPSVAR: knappSvar(b.get() & 255, b.get() & 255); break;
                default: uppdatering.bit(b);
            }
        });
    }

    // ---- svaren från datorn, på skärmens tråd

    private void tappad() {
        dator = OKANT;
        h.removeCallbacks(mikUteblev);
        mikOnskad = null;
        h.removeCallbacks(knappUteblev);
        knapplista = vantarPa = knappVantar = -1;
        slapp();
        samtal.franskild();
        uppdatering.franskild();
        if (vantarSvar) {
            h.removeCallbacks(ingetSvar);
            vantarSvar = false;
            visa("Kontakten bröts", "", true);
        }
    }

    private void datornsLage(int bitar, int version) {
        if (lage != Lank.ANSLUTEN) return;
        dator = bitar;
        erbjuden = version;
        if (version > egenVersion && version != avbojd && !uppdatering.pagar()) nyVersion = true;
        if (mikOnskad != null && mikOnskad == ((bitar & MIK_HORS) != 0)) {
            h.removeCallbacks(mikUteblev);
            if (mikOnskad) vibrera(200);      // ett långt: du hörs
            else vibrera(TYST);               // två korta: du är tyst
            mikOnskad = null;
        }
        rita();
    }

    /** Lägena där HK-47 svarar: frågan, väntan och svaret visas i båda. */
    private static boolean fragar(int lage) {
        return lage == Ikoner.HK || lage == Ikoner.SKARMEN;
    }

    private boolean datorLast() {
        return dator != OKANT && (dator & LAST) != 0;
    }

    @Override
    public boolean skicka(int typ, byte[] data) {
        Lank.Session s = lank.session();
        return s != null && s.skicka(typ, data);
    }

    @Override
    public void samtalAndrat(boolean nyttSvar) {
        if (samtal.slag() != Samtal.VANTAR) {
            slutaVanta();
        } else if (!hkTand && framme) {
            hkTand = true;
            Vantan.borja(this);
            h.postDelayed(slackHk, KVAR_HK_MS);
        }
        if (nyttSvar) {
            vibreraSvaret();
            if (!fragar(val) && inspelning == null && !vantarSvar) visa("HK-47 har svarat", "", false);
        }
        if (samtal.later()) klipp.tyst();   // rösten går före
        if (!framme && !samtal.pagar()) hallKontakten(KVAR_MS);
        rita();
    }

    @Override
    public void uppdateringAndrad(String rad) {
        uppdateringsrad = rad;
        rita();
    }

    @Override
    public void uppdateringFel(String rad) {
        visa("Ingen uppdatering", rad, true);
    }

    @Override
    public void fragaAnvandaren(Intent i) {
        if (!aktiv) {   // Android stoppar rutan utan besked när appen är i bakgrunden
            vantandeFraga = i;
            return;
        }
        try {
            startActivity(i);
        } catch (ActivityNotFoundException | SecurityException e) {
            Log.w("Klockmick", "installation: " + e.getClass().getSimpleName());
            uppdatering.avbryt("Klockan sa nej");
        }
    }

    // ---- det som syns

    private static String grupp(String kod, int i) {
        return kod.substring(i, i + 4) + " " + kod.substring(i + 4, i + 8);
    }

    private void visa(String text, String under, boolean fel) {
        besked = text;
        beskedRad = under;
        beskedFel = fel;
        h.removeCallbacks(rensaBesked);
        h.postDelayed(rensaBesked, fel ? 4000 : 1500);
        if (framme) vibrera(fel ? 250 : 20);
        rita();
    }

    private void vibrera(long... monster) {
        long[] m = monster.length == 1 ? new long[]{0, monster[0]} : monster;
        getSystemService(VibratorManager.class).getDefaultVibrator().vibrate(VibrationEffect.createWaveform(m, -1));
    }

    /** Svaret vibrerar som en avisering, för annars vibrerar klockan inte när skärmen är släckt. */
    private void vibreraSvaret() {
        getSystemService(VibratorManager.class).getDefaultVibrator().vibrate(VibrationEffect.createWaveform(SVARAT, -1),
                VibrationAttributes.createForUsage(VibrationAttributes.USAGE_NOTIFICATION));
    }

    private void hallTand(boolean ja) {
        if (ja) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    private void rita() {
        boolean talar = inspelning != null, upptagen = talar || vantarSvar;
        String kod = minne.kod();
        hallTand(upptagen || (kodTand && !kod.isEmpty()) || hkTand || samtal.later() || mikOnskad != null
                || vantarPa >= 0 || uppdatering.pagar());
        boolean ledig = kod.isEmpty() && harMik() && !upptagen && besked.isEmpty() && !uppdatering.pagar();
        boolean text = ledig && (nyVersion || fragar(val) && samtal.harText());
        yta.visaText(text);
        if (text) {
            ritaText();
            // Svaret räknas som läst när det syns, och först då börjar rösten. Den hämtas från datorn.
            if (!nyVersion && framme && lage == Lank.ANSLUTEN) samtal.last();
            return;
        }
        boolean rutor = ledig && val == Ikoner.KNAPPAR && lage == Lank.ANSLUTEN && !datorLast()
                && (vantarPa < 0 || knappVantar >= 0);   // väntar ett tryck på en lista som har bytts visas "Vänta ..."
        yta.visaKnappar(rutor);
        if (rutor) yta.knappar.markera(knappVantar, knappKlar);
        yta.visaLagen(kod.isEmpty() && harMik() && !upptagen && !uppdatering.pagar());
        yta.markera(val, samtal.olast(), dator != OKANT && (dator & MIK_HORS) == 0 && (dator & MIK_FINNS) != 0);
        vy.ikon(talar || vantarSvar ? sant : val);
        if (!kod.isEmpty()) {
            vy.visaKod(grupp(kod, 0), grupp(kod, 8));
        } else if (!harMik()) {
            vy.visa(Vy.GRA, "Klockans mikrofon", "Tryck för att tillåta", false);
        } else if (talar && !mikOppen) {
            vy.visa(Vy.GUL, "Vänta ...", "", false);
        } else if (talar) {
            vy.visa(Vy.ROD, "Lyssnar", "Släpp när du är klar", true);
        } else if (!besked.isEmpty()) {
            vy.visa(beskedFel ? Vy.ROD : Vy.GRON, besked, beskedRad, false);
        } else if (uppdatering.pagar()) {
            vy.visa(Vy.GUL, "Ny version", uppdateringsrad, false);
        } else if (vantarSvar) {
            vy.visa(Vy.GUL, VANTAN[sant], "", false);
        } else if (lage == Lank.ANSLUTEN) {
            ritaRedo();
        } else if (lage == Lank.EJ_PARKOPPLAD) {
            vy.visa(Vy.GUL, "Inte parkopplad", "Installera från datorn", false);
        } else {
            vy.visa(Vy.GRA, lage == Lank.INGET_WIFI ? "Startar wifi ..." : "Söker datorn ...", "", false);
        }
    }

    /** Det valda läget när allt är klart att användas. */
    private void ritaRedo() {
        String hall = "Håll in och prata";
        if (vantarPa >= 0) {   // datorn arbetar fortfarande med en egen knapp
            vy.visa(Vy.GUL, "Vänta ...", "", false);
        } else if (val == Ikoner.MIKROFON_AV) {
            ritaMikrofonen();
        } else if (val == Ikoner.ANTECKNA) {
            vy.visa(Vy.TEAL, "Anteckna", hall, false);
        } else if (fragar(val) && samtal.slag() == Samtal.VANTAR) {
            vy.visa(Vy.GUL, "HK-47 tänker ...", "Ungefär en minut", false);
        } else if (fragar(val) && dator != OKANT && (dator & HK_IGANG) == 0) {
            vy.visa(Vy.GRA, "HK-47 svarar inte", "Är den igång?", false);
        } else if (val == Ikoner.HK) {
            vy.visa(Vy.TEAL, "Fråga HK-47", hall, false);
        } else if (datorLast()) {
            vy.visa(Vy.GUL, "Datorn är låst", val == Ikoner.DIKTERA ? "Håll in: anteckna" : "", false);
        } else if (val == Ikoner.SKARMEN) {
            vy.visa(Vy.TEAL, "Fråga om skärmen", hall, false);
        } else {
            vy.visa(Vy.TEAL, hall, "", false);
        }
    }

    private void ritaMikrofonen() {
        boolean hors = (dator & MIK_HORS) != 0;
        vy.ikon(dator != OKANT && hors ? Ikoner.DIKTERA : Ikoner.MIKROFON_AV);
        if (dator == OKANT || mikOnskad != null) {
            vy.visa(Vy.GUL, "Vänta ...", "", false);
        } else if ((dator & MIK_FINNS) == 0) {
            vy.visa(Vy.GRA, "Ingen mikrofon", "på datorn", false);
        } else if (hors) {
            vy.visa(Vy.ROD, "Du hörs", "Tryck: stäng av", false);
        } else {
            vy.visa(Vy.GRON, "Du är tyst", "Tryck: slå på", false);
        }
    }

    private void ritaText() {
        Rund v = yta.text.vanster, hoger = yta.text.hoger;
        int slag = samtal.slag();
        v.setVisibility(nyVersion || slag != Samtal.FEL ? View.VISIBLE : View.GONE);
        if (nyVersion) {
            yta.text.visa("Ny version", "Datorn har en ny version av Klockmick. Ska klockan installera den?");
            v.visa(Ikoner.KRYSS, "Senare", GRATT, VITT, false);
            hoger.visa(Ikoner.BOCK, "Installera", Vy.TEAL, SVART, false);
            return;
        }
        yta.text.visa(slag != Samtal.HORDE ? "HK-47" : samtal.medBild() ? "Skicka med skärmbild?" : "Skicka till HK-47?", samtal.text());
        if (slag == Samtal.HORDE) v.visa(Ikoner.KRYSS, "Ångra", GRATT, VITT, false);
        else v.visa(samtal.later() ? Ikoner.STOPP : Ikoner.HOGTALARE, samtal.later() ? "Tysta" : "Läs upp", GRATT, VITT, false);
        hoger.visa(Ikoner.BOCK, slag == Samtal.HORDE ? "Skicka" : "Klar", slag == Samtal.HORDE ? Vy.TEAL : GRATT,
                slag == Samtal.HORDE ? SVART : VITT, false);
    }
}
