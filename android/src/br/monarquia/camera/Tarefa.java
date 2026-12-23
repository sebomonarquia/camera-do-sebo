package br.monarquia.camera;

import android.app.job.JobParameters;
import android.app.job.JobService;

public class Tarefa extends JobService {
    @Override public boolean onStartJob(final JobParameters p) {
        if (Banco.de(this).pendentes().isEmpty()) return false;
        new Thread(new Runnable() {
            public void run() {
                boolean ok = Envio.rodar(Tarefa.this, true);
                jobFinished(p, !ok && p.getJobId() == 2);
            }
        }).start();
        return true;
    }

    @Override public boolean onStopJob(JobParameters p) { return p.getJobId() == 2; }
}
