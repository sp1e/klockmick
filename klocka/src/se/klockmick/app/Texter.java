package se.klockmick.app;

/** Datorns svarskoder i klartext: {rubrik, rad}. Samma koder som i diktering.py. */
final class Texter {
    static final int KLAR = 0, TIDSGRANS = 5, ANTECKNAT = 9, SENARE = 10, KNAPP_KLAR = 15, INGEN_KNAPP = 16;

    private Texter() {}

    static String[] resultat(int kod) {
        switch (kod) {
            case KLAR: return rad("Skickat", "");
            case 1: return rad("Datorn är låst", "");
            case 2: return rad("Ljudkabeln saknas", "");
            case 3: return rad("Wispr är inte igång", "");
            case 4: return rad("Datorn är upptagen", "");
            case TIDSGRANS: return rad("Tidsgränsen nådd", "");
            case 6: return rad("Kontakten bröts", "");
            case 8: return rad("Fel mikrofon", "Välj CABLE i Wispr");
            case ANTECKNAT: return rad("Antecknat", "");
            case SENARE: return rad("Sparat", "Skrivs ut senare");
            case 11: return rad("Hörde inget tal", "");
            case 12: return rad("HK-47 svarar inte", "Är den igång?");
            case 13: return rad("Gick inte att spara", "");
            case 14: return rad("Ingen skärmbild", "Försök igen");
            case KNAPP_KLAR: return rad("Klart", "");
            case INGEN_KNAPP: return rad("Knapparna ändrades", "Tryck igen");
            case 17: return rad("Det gick inte", "Titta på datorn");
            default: return rad("Fel på datorn", "");
        }
    }

    static boolean lyckat(int kod) {
        return kod == KLAR || kod == ANTECKNAT || kod == SENARE || kod == KNAPP_KLAR;
    }

    private static String[] rad(String rubrik, String under) {
        return new String[]{rubrik, under};
    }
}
