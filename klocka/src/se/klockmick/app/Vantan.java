package se.klockmick.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.IBinder;
import android.util.Log;

/**
 * Håller nätet öppet för appen medan HK-47 tänker och skärmen är släckt. Utan en förgrundstjänst stänger Android av
 * nätet för appen fem sekunder efter att skärmen har släckts, även när appen håller klockan vaken.
 */
public class Vantan extends Service {
    private static final String TAGG = "Klockmick", KANAL = "hk47";

    /** Går bara att anropa medan appen är framme. */
    static void borja(Context c) {
        try {
            c.startService(new Intent(c, Vantan.class));
        } catch (IllegalStateException e) {   // appen hann gå i bakgrunden; då kommer svaret när den öppnas igen
            Log.i(TAGG, "väntan: " + e.getClass().getSimpleName());
        }
    }

    static void sluta(Context c) {
        c.stopService(new Intent(c, Vantan.class));
    }

    @Override
    public int onStartCommand(Intent i, int flaggor, int id) {
        getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel(KANAL, "HK-47", NotificationManager.IMPORTANCE_LOW));
        Notification n = new Notification.Builder(this, KANAL).setSmallIcon(getApplicationInfo().icon)
                .setContentTitle("HK-47 tänker ...").build();
        try {
            startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);
        } catch (IllegalStateException | SecurityException e) {
            Log.i(TAGG, "väntan: " + e.getClass().getSimpleName());
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    @Override
    public IBinder onBind(Intent i) {
        return null;
    }
}
