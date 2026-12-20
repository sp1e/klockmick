package se.klockmick.app;

import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;

import java.math.BigInteger;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.Principal;
import java.security.PrivateKey;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.security.spec.ECGenParameterSpec;
import java.util.Arrays;
import java.util.Date;
import java.util.Locale;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import javax.net.ssl.KeyManager;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLEngine;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509ExtendedKeyManager;
import javax.net.ssl.X509ExtendedTrustManager;
import javax.security.auth.x500.X500Principal;

/** Klockans nyckel i Android Keystore, och TLS som bara godtar den parkopplade datorns certifikat. */
final class Nycklar {
    private static final String ALIAS = "klockmick";

    private Nycklar() {}

    /** Skapar en ny nyckel som inte går att läsa ut ur klockan. Returnerar certifikatet till datorn. */
    static byte[] skapa() throws Exception {
        KeyPairGenerator g = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore");
        g.initialize(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN)
                .setAlgorithmParameterSpec(new ECGenParameterSpec("secp256r1"))
                // TLS signerar ett färdigt hashvärde, därför också DIGEST_NONE.
                .setDigests(KeyProperties.DIGEST_NONE, KeyProperties.DIGEST_SHA256)
                .setCertificateSubject(new X500Principal("CN=Klockmick klocka"))
                .setCertificateSerialNumber(BigInteger.valueOf(System.currentTimeMillis()))
                .setCertificateNotBefore(new Date(1577836800000L))   // 2020-01-01
                .setCertificateNotAfter(new Date(2524521600000L))    // 2049-12-31
                .build());
        g.generateKeyPair();
        return lager().getCertificate(ALIAS).getEncoded();
    }

    static SSLSocketFactory tls(byte[] datorCert) throws Exception {
        KeyStore l = lager();
        PrivateKey nyckel = (PrivateKey) l.getKey(ALIAS, null);
        X509Certificate cert = (X509Certificate) l.getCertificate(ALIAS);
        if (nyckel == null || cert == null) throw new GeneralSecurityException("klockans nyckel saknas");
        SSLContext c = SSLContext.getInstance("TLSv1.3");
        c.init(new KeyManager[]{new EgenNyckel(nyckel, cert)}, new TrustManager[]{new BaraDatorn(datorCert)}, null);
        return c.getSocketFactory();
    }

    /** 16 siffror över båda certifikaten och söknyckeln. Datorn räknar ut samma kod, se identitet.py. */
    static String parkod(byte[] dator, byte[] klocka, byte[] sok) throws GeneralSecurityException {
        MessageDigest h = MessageDigest.getInstance("SHA-256");
        byte[] d = h.digest(dator), k = h.digest(klocka);
        h.update("klockmick-kod\u0001".getBytes(StandardCharsets.US_ASCII));
        h.update(d);
        h.update(k);
        BigInteger tal = new BigInteger(1, Arrays.copyOf(h.digest(sok), 8)).mod(BigInteger.TEN.pow(16));
        return String.format(Locale.ROOT, "%016d", tal);
    }

    static byte[] hmac(byte[] nyckel, byte[]... delar) throws GeneralSecurityException {
        Mac m = Mac.getInstance("HmacSHA256");
        m.init(new SecretKeySpec(nyckel, "HmacSHA256"));
        for (byte[] d : delar) m.update(d);
        return m.doFinal();
    }

    private static KeyStore lager() throws Exception {
        KeyStore l = KeyStore.getInstance("AndroidKeyStore");
        l.load(null);
        return l;
    }

    /** Godtar ett enda certifikat, byte för byte. Utfärdare, namn och systemets rotcertifikat spelar ingen roll. */
    private static final class BaraDatorn extends X509ExtendedTrustManager {
        private final byte[] vantat;

        BaraDatorn(byte[] vantat) {
            this.vantat = vantat.clone();
        }

        private void kontrollera(X509Certificate[] kedja) throws CertificateException {
            if (kedja == null || kedja.length != 1 || !MessageDigest.isEqual(kedja[0].getEncoded(), vantat)) {
                throw new CertificateException("inte den parkopplade datorn");
            }
        }

        @Override public void checkServerTrusted(X509Certificate[] k, String t) throws CertificateException {
            kontrollera(k);
        }

        @Override public void checkServerTrusted(X509Certificate[] k, String t, Socket s) throws CertificateException {
            kontrollera(k);
        }

        @Override public void checkServerTrusted(X509Certificate[] k, String t, SSLEngine e) throws CertificateException {
            kontrollera(k);
        }

        @Override public void checkClientTrusted(X509Certificate[] k, String t) throws CertificateException {
            throw new CertificateException("klockan tar inte emot anslutningar");
        }

        @Override public void checkClientTrusted(X509Certificate[] k, String t, Socket s) throws CertificateException {
            checkClientTrusted(k, t);
        }

        @Override public void checkClientTrusted(X509Certificate[] k, String t, SSLEngine e) throws CertificateException {
            checkClientTrusted(k, t);
        }

        @Override public X509Certificate[] getAcceptedIssuers() {
            return new X509Certificate[0];
        }
    }

    private static final class EgenNyckel extends X509ExtendedKeyManager {
        private final PrivateKey nyckel;
        private final X509Certificate cert;

        EgenNyckel(PrivateKey nyckel, X509Certificate cert) {
            this.nyckel = nyckel;
            this.cert = cert;
        }

        @Override public String chooseClientAlias(String[] typer, Principal[] utfardare, Socket s) {
            return ALIAS;
        }

        @Override public String[] getClientAliases(String typ, Principal[] utfardare) {
            return new String[]{ALIAS};
        }

        @Override public X509Certificate[] getCertificateChain(String alias) {
            return new X509Certificate[]{cert};
        }

        @Override public PrivateKey getPrivateKey(String alias) {
            return nyckel;
        }

        @Override public String chooseServerAlias(String typ, Principal[] utfardare, Socket s) {
            return null;
        }

        @Override public String[] getServerAliases(String typ, Principal[] utfardare) {
            return null;
        }
    }
}
