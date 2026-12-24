package se.klockmick.app;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;

import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;

/**
 * Den krypterade anslutningen till datorn. Går bara över wifi och bara till en adress på klockans eget
 * lokala nät. Inget ljud sparas för senare: bryts kontakten är dikteringen slut.
 */
final class Lank {
    interface Lyssnare {
        void lage(int lage);

        void resultat(int kod);

        /** LAGE, HK_TEXT, HK_LJUD, APP, APP_BIT, KLIPP, KNAPPAR eller KNAPPSVAR. Längden är kontrollerad. */
        void meddelande(int typ, ByteBuffer data);
    }

    static final int AV = 0, INGET_WIFI = 1, SOKER = 2, ANSLUTEN = 3, EJ_PARKOPPLAD = 4;

    // Klockan -> datorn
    static final int START = 0x01, LJUD = 0x02, STOPP = 0x03, PING = 0x05, HEJ = 0x06, MIK = 0x07, HK_SKICKA = 0x08,
            HK_KASTA = 0x09, HAMTA = 0x0A, HK_TALA = 0x0B, OPPNAT = 0x0C, KNAPP = 0x0D;
    // Datorn -> klockan
    static final int LAGE = 0x14, HK_TEXT = 0x15, HK_LJUD = 0x16, APP = 0x17, APP_BIT = 0x18, KLIPP = 0x19,
            KNAPPAR = 0x1A, KNAPPSVAR = 0x1B;
    private static final int VALKOMMEN = 0x10, PONG = 0x11, RESULTAT = 0x13, MAX_BIT = 16000, MAX_TEXT = 12000;
    private static final byte[] FRAGA = "KMIC?\u0001".getBytes(StandardCharsets.US_ASCII);
    private static final byte[] SVAR = "KMIC!\u0001".getBytes(StandardCharsets.US_ASCII);
    private static final String TAGG = "Klockmick";

    /** En anslutning. Kön rymmer två sekunder ljud; blir den full är nätet för dåligt. */
    final class Session {
        private final SSLSocket s;
        private final ArrayBlockingQueue<byte[]> ut = new ArrayBlockingQueue<>(100);
        private volatile boolean oppen = true;

        Session(SSLSocket s) {
            this.s = s;
        }

        boolean skicka(int typ, byte[] data) {
            int n = data == null ? 0 : data.length;
            byte[] ram = new byte[3 + n];
            ram[0] = (byte) typ;
            ram[1] = (byte) (n >> 8);
            ram[2] = (byte) n;
            if (n > 0) System.arraycopy(data, 0, ram, 3, n);
            if (oppen && ut.offer(ram)) return true;
            stang();
            return false;
        }

        void stang() {
            oppen = false;
            stangTyst(s);
        }

        private void skrivare() {
            try {
                OutputStream o = s.getOutputStream();
                long ping = System.nanoTime();
                while (oppen) {
                    byte[] ram = ut.poll(500, TimeUnit.MILLISECONDS);
                    if (ram != null) o.write(ram);
                    if (System.nanoTime() - ping > 2_000_000_000L) {
                        ping = System.nanoTime();
                        o.write(new byte[]{PING, 0, 0});
                    }
                    o.flush();
                }
            } catch (IOException e) {
                Log.i(TAGG, "skrivning: " + e.getClass().getSimpleName());
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            } finally {
                stang();
            }
        }

        private void lasare() throws IOException {
            DataInputStream in = new DataInputStream(s.getInputStream());
            while (oppen) {
                int typ = in.readUnsignedByte(), n = in.readUnsignedShort();
                if (typ == VALKOMMEN && n == 0) {   // först nu har datorn godkänt klockans nyckel
                    skicka(HEJ, ByteBuffer.allocate(4).putInt(version).array());
                    session = this;
                    lyssnare.lage(ANSLUTEN);
                } else if (typ == RESULTAT && n == 1) {
                    lyssnare.resultat(in.readUnsignedByte());
                } else if (rattLangd(typ, n)) {
                    byte[] data = new byte[n];
                    in.readFully(data);
                    lyssnare.meddelande(typ, ByteBuffer.wrap(data));
                } else if (typ != PONG || n != 0) {
                    throw new IOException("okänt svar");
                }
            }
        }

        private boolean rattLangd(int typ, int n) {
            switch (typ) {
                case LAGE: return n == 5;
                case HK_TEXT: return n >= 3 && n <= 3 + MAX_TEXT;
                case HK_LJUD: return n >= 3 && n <= 3 + MAX_BIT;
                case APP: return n == 40;
                case APP_BIT: return n > 0 && n <= MAX_BIT;
                case KLIPP: return n >= 1 && n <= 1 + MAX_BIT;
                case KNAPPAR: return n >= 2 && n <= Knappvy.MAX_BYTE;
                case KNAPPSVAR: return n == 2;
                default: return false;
            }
        }
    }

    private final Minne minne;
    private final int version;
    private final Lyssnare lyssnare;
    private final ConnectivityManager cm;
    private final SecureRandom slump = new SecureRandom();
    private final Object las = new Object();
    private final Handler vakt = new Handler(Looper.getMainLooper());

    private volatile Network wifi;
    private volatile Session session;
    private volatile Socket pagaende;
    private volatile int varv;   // ändras vid start och stopp; en tråd med fel varv avslutar sig
    private boolean igang;
    private ConnectivityManager.NetworkCallback cb;

    Lank(Context c, Lyssnare lyssnare) {
        this.minne = new Minne(c);
        this.version = Uppdatering.egenVersion(c);
        this.lyssnare = lyssnare;
        this.cm = c.getSystemService(ConnectivityManager.class);
    }

    Session session() {
        return session;
    }

    synchronized void starta() {
        if (igang) return;
        igang = true;
        final int mitt = varv + 1;
        varv = mitt;
        cb = new ConnectivityManager.NetworkCallback() {
            @Override public void onAvailable(Network n) {
                wifi = n;
                vack();
            }

            @Override public void onLost(Network n) {
                if (n.equals(wifi)) {
                    wifi = null;
                    stangTyst(pagaende);
                }
            }
        };
        // Klockan håller wifi avstängt när den kan gå via telefonen; det här slår på det.
        cm.requestNetwork(new NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
                .removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).build(), cb);
        new Thread(() -> slinga(mitt), "klockmick-lank").start();
    }

    synchronized void stoppa() {
        if (!igang) return;
        igang = false;
        varv = varv + 1;
        cm.unregisterNetworkCallback(cb);
        wifi = null;
        stangTyst(pagaende);
        vack();
        lyssnare.lage(AV);
    }

    private void vack() {
        synchronized (las) {
            las.notifyAll();
        }
    }

    private void vanta(long ms) {
        synchronized (las) {
            try {
                las.wait(ms);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }
    }

    private void slinga(int mitt) {
        long paus = 300;
        while (varv == mitt && !Thread.currentThread().isInterrupted()) {
            Network n = wifi;
            byte[] cert = minne.datorCert(), nyckel = minne.sokNyckel();
            if (cert == null || nyckel == null || n == null) {
                lyssnare.lage(cert == null || nyckel == null ? EJ_PARKOPPLAD : INGET_WIFI);
                vanta(1000);
                continue;
            }
            lyssnare.lage(SOKER);
            boolean lyckades = false;
            try {
                lyckades = anslut(n, Nycklar.tls(cert), nyckel, mitt);
            } catch (Exception e) {
                Log.i(TAGG, "anslutning: " + e.getClass().getSimpleName());
            }
            if (varv != mitt) return;
            paus = lyckades ? 300 : Math.min(paus * 2, 3000);
            vanta(paus);
        }
    }

    /** Provar den sparade adressen och sedan en sökning. Sant om anslutningen kom igång. */
    private boolean anslut(Network n, SSLSocketFactory tls, byte[] nyckel, int mitt) throws Exception {
        LinkProperties lp = cm.getLinkProperties(n);
        InetAddress sparad = Adress.ipv4(minne.ip());
        if (Adress.paSammaNat(sparad, lp)) {
            try {
                return kor(n, tls, new InetSocketAddress(sparad, minne.port()), mitt);
            } catch (IOException e) {
                Log.i(TAGG, "sparad adress: " + e.getClass().getSimpleName());
            }
        }
        InetSocketAddress hittad = varv == mitt ? leta(n, lp, nyckel) : null;
        return hittad != null && kor(n, tls, hittad, mitt);
    }

    private boolean kor(Network n, SSLSocketFactory tls, InetSocketAddress dit, int mitt) throws IOException {
        Socket ra = n.getSocketFactory().createSocket();
        pagaende = ra;
        Runnable bryt = () -> stangTyst(ra);
        Session ses = null;
        try {
            if (varv != mitt) return false;
            ra.setTcpNoDelay(true);
            ra.setSendBufferSize(16 * 1024);   // håller nere hur gammalt ljud kan bli i kön
            ra.connect(dit, 1500);
            ra.setSoTimeout(6000);
            SSLSocket s = (SSLSocket) tls.createSocket(ra, dit.getAddress().getHostAddress(), dit.getPort(), true);
            s.setEnabledProtocols(new String[]{"TLSv1.3"});
            vakt.postDelayed(bryt, 6000);   // hela handskakningen, även om motparten svarar en byte i taget
            s.startHandshake();   // datorns certifikat kontrolleras här, innan klockan skickar något
            vakt.removeCallbacks(bryt);
            ses = new Session(s);
            minne.sparaAdress(dit.getAddress().getHostAddress(), dit.getPort());
            new Thread(ses::skrivare, "klockmick-ut").start();
            ses.lasare();
            return true;
        } catch (IOException e) {
            if (ses != null && session == ses) return true;   // den var igång och bröts
            throw e;
        } finally {
            vakt.removeCallbacks(bryt);
            if (ses != null) {
                if (session == ses) session = null;
                ses.stang();
            }
            stangTyst(ra);
        }
    }

    /** Frågar på det lokala nätet efter datorn. Fråga och svar är signerade med söknyckeln. */
    private InetSocketAddress leta(Network n, LinkProperties lp, byte[] nyckel)
            throws IOException, GeneralSecurityException {
        InetAddress alla = Adress.alla(lp);
        if (alla == null) return null;
        byte[] tal = new byte[16];
        slump.nextBytes(tal);
        byte[] fraga = foga(FRAGA, tal, Nycklar.hmac(nyckel, FRAGA, tal));
        try (DatagramSocket ds = new DatagramSocket()) {
            n.bindSocket(ds);
            ds.setBroadcast(true);
            for (int i = 0; i < 3; i++) {
                ds.send(new DatagramPacket(fraga, fraga.length, alla, minne.port() + 1));
                InetSocketAddress svar = vantaSvar(ds, lp, tal, nyckel);
                if (svar != null) return svar;
            }
        }
        return null;
    }

    private InetSocketAddress vantaSvar(DatagramSocket ds, LinkProperties lp, byte[] tal, byte[] nyckel)
            throws IOException, GeneralSecurityException {
        byte[] buf = new byte[64];
        long slut = System.nanoTime() + 400_000_000L, kvar;
        while ((kvar = (slut - System.nanoTime()) / 1_000_000) > 0) {
            ds.setSoTimeout((int) kvar);
            DatagramPacket p = new DatagramPacket(buf, buf.length);
            try {
                ds.receive(p);
            } catch (SocketTimeoutException e) {
                return null;
            }
            int port = tolka(Arrays.copyOf(buf, p.getLength()), tal, nyckel);
            if (port > 0 && Adress.paSammaNat(p.getAddress(), lp)) return new InetSocketAddress(p.getAddress(), port);
        }
        return null;
    }

    /** Porten ur ett äkta svar på just den här frågan, annars 0. */
    private static int tolka(byte[] b, byte[] tal, byte[] nyckel) throws GeneralSecurityException {
        if (b.length != 40 || !Arrays.equals(Arrays.copyOf(b, 6), SVAR)) return 0;
        byte[] port = Arrays.copyOfRange(b, 6, 8);
        if (!MessageDigest.isEqual(Arrays.copyOfRange(b, 8, 40), Nycklar.hmac(nyckel, SVAR, tal, port))) return 0;
        return (port[0] & 255) << 8 | (port[1] & 255);
    }

    private static byte[] foga(byte[]... delar) {
        int n = 0;
        for (byte[] d : delar) n += d.length;
        byte[] ut = new byte[n];
        int i = 0;
        for (byte[] d : delar) {
            System.arraycopy(d, 0, ut, i, d.length);
            i += d.length;
        }
        return ut;
    }

    private static void stangTyst(Socket s) {
        if (s == null) return;
        try {
            s.close();
        } catch (IOException e) {
            Log.i(TAGG, "stängning: " + e.getClass().getSimpleName());
        }
    }
}
