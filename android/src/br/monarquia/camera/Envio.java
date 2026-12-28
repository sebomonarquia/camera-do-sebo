package br.monarquia.camera;

import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.content.ComponentName;
import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.List;
import java.util.concurrent.locks.ReentrantLock;

/** Manda para o PC tudo o que está esperando. Pode ser chamado quantas vezes quiser. */
class Envio {
    static final int SEM_WIFI = 0, SEM_PC = 1, SEM_CODIGO = 2, LIGADO = 3, PROCURANDO = 4;
    static volatile int situacao = PROCURANDO;
    static volatile long mudou = 0;
    private static final ReentrantLock trava = new ReentrantLock();
    private static volatile long ultimaVarredura = 0;

    /** Usa sempre o Wi-Fi, mesmo que ele esteja sem internet e o Android prefira os dados móveis. */
    static Rede rede(Context c) {
        final Network w = wifi(c);
        if (w == null) return null;
        return new Rede(new Rede.Abridor() {
            public HttpURLConnection abrir(URL u) throws IOException { return (HttpURLConnection) w.openConnection(u, java.net.Proxy.NO_PROXY); }
            public void prender(DatagramSocket s) throws IOException { w.bindSocket(s); }
        });
    }

    static Network wifi(Context c) {
        ConnectivityManager m = (ConnectivityManager) c.getSystemService(Context.CONNECTIVITY_SERVICE);
        for (Network n : m.getAllNetworks()) {
            NetworkCapabilities k = m.getNetworkCapabilities(n);
            if (k != null && !k.hasTransport(NetworkCapabilities.TRANSPORT_VPN)
                    && (k.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || k.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))) return n;
        }
        return null;
    }

    static void estado(int s) { if (situacao != s) { situacao = s; mudou++; } }

    /** Devolve true se não sobrou nada para enviar. */
    static boolean rodar(Context c, boolean fundo) {
        if (!trava.tryLock()) return false;
        Banco b = Banco.de(c);
        try {
            b.limpar();
            String chave = b.pref.getString("chave", ""), id = b.pref.getString("pc", ""), serie = b.pref.getString("serie", "x");
            Rede r = rede(c);
            if (r == null) { estado(SEM_WIFI); return b.pendentes().isEmpty(); }
            if (chave.length() == 0) { estado(SEM_CODIGO); return true; }
            // a varredura completa é pesada: no máximo uma por minuto
            boolean varrer = fundo && System.currentTimeMillis() - ultimaVarredura > 60000;
            if (varrer) ultimaVarredura = System.currentTimeMillis();
            Rede.Pc pc = r.procurar(b.pref.getString("endereco", ""), id, varrer);
            if (pc == null) { estado(SEM_PC); return b.pendentes().isEmpty(); }
            if (!pc.endereco.equals(b.pref.getString("endereco", ""))) b.pref.edit().putString("endereco", pc.endereco).apply();
            String hoje = Banco.hoje();
            int ultimo = r.oi(pc.endereco, chave, hoje, b.esperando());
            if (ultimo < 0) { b.pref.edit().remove("chave").apply(); estado(SEM_CODIGO); return true; }
            for (int i = 0; i < r.ultimos.length; i++) {
                String k = Banco.chaveUltimo(i, hoje);
                if (r.ultimos[i] > b.pref.getInt(k, 0)) b.pref.edit().putInt(k, r.ultimos[i]).apply();
            }
            if (r.apk != b.pref.getInt("apk", 0)) { b.pref.edit().putInt("apk", r.apk).apply(); mudou++; }
            estado(LIGADO);
            boolean tudo = true;
            int falhas = 0;
            for (Banco.Foto f : b.pendentes()) {
                if (f.estado == Banco.APAGAR) {
                    if (r.apagar(pc.endereco, chave, serie, f.dia, f.num, f.versao)) b.mudar(f, Banco.APAGAR, Banco.APAGADA);
                    else tudo = false;
                    continue;
                }
                File a = b.arquivo(f);
                if (!a.exists()) {               // apagada ou refeita agora há pouco: a próxima rodada resolve
                    Banco.Foto g = b.achar(f.dia, f.num);
                    if (g != null && g.estado == Banco.ESPERANDO && g.versao == f.versao) b.mudar(f, Banco.ESPERANDO, Banco.APAGAR);
                    tudo = false;
                    continue;
                }
                boolean ok = false;
                try {
                    ok = r.enviar(pc.endereco, chave, serie, f.dia, f.num, f.versao, f.hora, a, Math.max(0, b.esperando() - 1));
                } catch (IOException e) {
                    if (++falhas >= 2) throw e;
                }
                if (ok) { b.mudar(f, Banco.ESPERANDO, Banco.ENVIADA); mudou++; } else tudo = false;
            }
            novidades(b, r, pc.endereco, chave, serie);
            return tudo && b.pendentes().isEmpty();
        } catch (Exception e) {
            estado(SEM_PC);
            return false;
        } finally {
            trava.unlock();
        }
    }

    /** Traz do PC a miniatura já tratada e os avisos de recorte. */
    private static void novidades(Banco b, Rede r, String e, String chave, String serie) throws IOException {
        for (String dia : b.dias()) {
            if (b.contar("dia=? AND estado=1 AND pc NOT IN('pronta','duvida','falhou')", dia) == 0) continue;
            for (Rede.Situacao s : r.situacao(e, chave, serie, dia)) {
                Banco.Foto f = b.achar(dia, s.num);
                if (f == null || f.estado != Banco.ENVIADA || f.versao != s.versao || s.estado.equals(f.pc)) continue;
                if (s.estado.equals("pronta") || s.estado.equals("duvida")) {
                    byte[] m = r.mini(e, chave, serie, dia, s.num);
                    if (m == null) continue;
                    FileOutputStream o = new FileOutputStream(b.mini(f));
                    try { o.write(m); } finally { o.close(); }
                }
                b.situacao(dia, s);
                mudou++;
            }
        }
    }

    static boolean aguardandoPc(Banco b) { return b.contar("estado=1 AND pc NOT IN('pronta','duvida','falhou')") > 0; }

    /** Agenda o envio com o app fechado: de 15 em 15 minutos, no Wi-Fi, mesmo depois de reiniciar o celular. */
    static void agendar(Context c, boolean logo) {
        JobScheduler j = (JobScheduler) c.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        ComponentName t = new ComponentName(c, Tarefa.class);
        boolean tem = false;
        for (JobInfo i : j.getAllPendingJobs()) if (i.getId() == 1) tem = true;
        if (!tem) j.schedule(new JobInfo.Builder(1, t).setPeriodic(15 * 60000L).setPersisted(true)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_UNMETERED).build());
        if (logo) j.schedule(new JobInfo.Builder(2, t).setMinimumLatency(3000).setPersisted(true)
                .setBackoffCriteria(60000, JobInfo.BACKOFF_POLICY_LINEAR)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_UNMETERED).build());
    }
}
