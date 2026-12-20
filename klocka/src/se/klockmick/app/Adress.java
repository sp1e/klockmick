package se.klockmick.app;

import android.net.LinkAddress;
import android.net.LinkProperties;

import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.UnknownHostException;

/** IPv4-adresser som siffror, utan namnuppslag på nätet. */
final class Adress {
    private Adress() {}

    static InetAddress ipv4(String s) {
        if (s == null || !s.matches("\\d{1,3}(\\.\\d{1,3}){3}")) return null;
        String[] d = s.split("\\.");
        byte[] b = new byte[4];
        for (int i = 0; i < 4; i++) {
            int v = Integer.parseInt(d[i]);
            if (v > 255) return null;
            b[i] = (byte) v;
        }
        return avByte(b);
    }

    /** Sant om adressen ligger på samma lokala nät som klockans wifi. */
    static boolean paSammaNat(InetAddress a, LinkProperties lp) {
        if (!(a instanceof Inet4Address) || lp == null) return false;
        for (LinkAddress la : lp.getLinkAddresses()) {
            if (!anvandbar(la)) continue;
            int m = mask(la.getPrefixLength());
            if ((tal(a) & m) == (tal(la.getAddress()) & m)) return true;
        }
        return false;
    }

    /** Adressen som når alla på klockans lokala nät, eller null. */
    static InetAddress alla(LinkProperties lp) {
        if (lp == null) return null;
        for (LinkAddress la : lp.getLinkAddresses()) {
            if (!anvandbar(la)) continue;
            int v = tal(la.getAddress()) | ~mask(la.getPrefixLength());
            return avByte(new byte[]{(byte) (v >>> 24), (byte) (v >>> 16), (byte) (v >>> 8), (byte) v});
        }
        return null;
    }

    private static boolean anvandbar(LinkAddress la) {
        int p = la.getPrefixLength();
        return la.getAddress() instanceof Inet4Address && p >= 16 && p <= 30;
    }

    private static int mask(int prefix) {
        return -1 << (32 - prefix);
    }

    private static int tal(InetAddress a) {
        byte[] b = a.getAddress();
        return (b[0] & 255) << 24 | (b[1] & 255) << 16 | (b[2] & 255) << 8 | (b[3] & 255);
    }

    private static InetAddress avByte(byte[] b) {
        try {
            return InetAddress.getByAddress(b);
        } catch (UnknownHostException e) {
            throw new IllegalStateException(e);   // kan inte hända med fyra byte
        }
    }
}
