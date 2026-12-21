package se.klockmick.app;

import android.annotation.SuppressLint;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.Process;
import android.util.Log;

/** En intryckning av knappen: mikrofonen öppnas, ljudet skickas direkt och mikrofonen stängs igen. */
final class Inspelning extends Thread {
    interface Lyssnare {
        void mikrofonOppen();

        void niva(float niva);

        void slut(int utfall);
    }

    /** Efter SKICKAD och TIDSGRANS svarar datorn med ett resultat. Vid AVBRUTEN har inget skickats. */
    static final int SKICKAD = 0, TIDSGRANS = 1, AVBRUTEN = 2, BRUTEN = 3, MIKROFONFEL = 4;

    private static final int TAKT = 16000, RUTA = 640;
    private static final int MAX_RUTOR = 50 * 115;   // strax under datorns gräns på 120 s

    private final Lank.Session session;
    private final int lage;
    private final Lyssnare lyssnare;
    private volatile boolean hall = true;

    /** lage säger till datorn vad talet ska bli: en diktering, en fråga om skärmen, en anteckning eller ett ärende. */
    Inspelning(Lank.Session session, int lage, Lyssnare lyssnare) {
        super("klockmick-mik");
        this.session = session;
        this.lage = lage;
        this.lyssnare = lyssnare;
    }

    void slapp() {
        hall = false;
    }

    @Override
    public void run() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO);
        AudioRecord mik = null;
        boolean startad = false;
        int utfall = AVBRUTEN;
        try {
            long t0 = System.nanoTime();
            if (hall) mik = oppna();
            Log.i("Klockmick", "mikrofonen öppnades på " + (System.nanoTime() - t0) / 1_000_000 + " ms");
            if (hall) {   // knappen kan ha släppts medan mikrofonen öppnades
                startad = session.skicka(Lank.START, new byte[]{(byte) lage});
                if (startad) lyssnare.mikrofonOppen();
                utfall = startad ? spelaIn(mik) : BRUTEN;
            }
        } catch (IllegalStateException | IllegalArgumentException | SecurityException e) {
            Log.w("Klockmick", "mikrofon: " + e.getClass().getSimpleName());
            utfall = MIKROFONFEL;
        } finally {
            if (mik != null) mik.release();
            if (startad && !session.skicka(Lank.STOPP, null) && utfall != MIKROFONFEL) utfall = BRUTEN;
            lyssnare.slut(utfall);
        }
    }

    @SuppressLint("MissingPermission")   // Skarm kontrollerar behörigheten före start
    private static AudioRecord oppna() {
        int min = AudioRecord.getMinBufferSize(TAKT, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
        AudioRecord r = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, TAKT,
                AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, Math.max(min, RUTA * 16));
        try {
            r.startRecording();
            if (r.getRecordingState() != AudioRecord.RECORDSTATE_RECORDING) throw new IllegalStateException("upptagen");
            return r;
        } catch (IllegalStateException e) {
            r.release();
            throw e;
        }
    }

    private int spelaIn(AudioRecord mik) {
        byte[] ruta = new byte[RUTA];
        for (int i = 0; hall && i < MAX_RUTOR; i++) {
            for (int fylld = 0; fylld < RUTA; ) {
                int n = mik.read(ruta, fylld, RUTA - fylld);
                if (n <= 0) throw new IllegalStateException("läsfel " + n);
                fylld += n;
            }
            if (!session.skicka(Lank.LJUD, ruta)) return BRUTEN;
            if (i % 3 == 0) lyssnare.niva(niva(ruta));
        }
        return hall ? TIDSGRANS : SKICKAD;
    }

    /** Ljudstyrka 0..1, där 0 är -60 dB. */
    private static float niva(byte[] b) {
        double summa = 0;
        for (int i = 0; i < b.length; i += 2) {
            int v = (short) (b[i] & 255 | b[i + 1] << 8);
            summa += v * v;
        }
        double db = 20 * Math.log10(Math.max(1, Math.sqrt(summa / (b.length / 2.0))) / 32768);
        return (float) Math.max(0, Math.min(1, (db + 60) / 60));
    }
}
