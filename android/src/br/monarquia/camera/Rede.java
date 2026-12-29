package br.monarquia.camera;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.net.URLEncoder;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Conversa com o programa do PC. Sem nada de Android aqui, para poder ser testado fora do celular. */
public class Rede {
    public static final int PORTA = 8790, PORTA_BUSCA = 8791;

    public interface Abridor {
        HttpURLConnection abrir(URL u) throws IOException;
        void prender(DatagramSocket s) throws IOException;
    }

    public static class Pc {
        public String endereco, id, nome;
    }

    public static class Resposta {
        public int codigo;
        public byte[] corpo;
        public String texto() {
            try { return new String(corpo, "UTF-8"); } catch (IOException e) { return ""; }
        }
    }

    public static class Situacao {
        public int num, versao;
        public String estado, duvidas;
    }

    final Abridor ab;
    /** Versão do app que o PC tem para oferecer. 0 = desconhecida. */
    public int apk;
    /** Último item do dia em cada categoria, segundo o PC, na ordem de Banco.SIGLAS. */
    public final int[] ultimos = new int[4];

    public Rede(Abridor ab) { this.ab = ab; }

    // ------------ achar o PC ------------
    /** Tenta o último endereço, depois pergunta na rede, depois bate de porta em porta. */
    public Pc procurar(String ultimo, String idEsperado, boolean fundo) {
        if (ultimo != null && ultimo.length() > 0) {
            Pc p = ola(ultimo, 1500);
            if (serve(p, idEsperado)) return p;
        }
        for (int i = 0; i < 2; i++) {
            for (Pc p : perguntar(900)) if (serve(p, idEsperado)) return p;
        }
        return fundo ? varrer(idEsperado) : null;
    }

    private static boolean serve(Pc p, String id) {
        return p != null && (id == null || id.length() == 0 || id.equals(p.id));
    }

    public Pc ola(String endereco, int espera) {
        try {
            Resposta r = pedir("GET", endereco, "/celular/ola", null, null, espera);
            if (r.codigo != 200) return null;
            Pc p = new Pc();
            p.id = campo(r.texto(), "sebo");
            p.nome = campo(r.texto(), "nome");
            p.endereco = endereco;
            return p.id == null ? null : p;
        } catch (IOException e) {
            return null;
        }
    }

    List<Pc> perguntar(int espera) {
        List<Pc> achados = new ArrayList<Pc>();
        DatagramSocket s = null;
        try {
            s = new DatagramSocket();
            s.setBroadcast(true);
            s.setSoTimeout(espera);
            ab.prender(s);
            byte[] m = "SEBO?".getBytes("UTF-8");
            Set<InetAddress> alvos = new LinkedHashSet<InetAddress>();
            for (InterfaceAddress a : locais()) if (a.getBroadcast() != null) alvos.add(a.getBroadcast());
            alvos.add(InetAddress.getByName("255.255.255.255"));
            for (InetAddress a : alvos) {
                try { s.send(new DatagramPacket(m, m.length, a, PORTA_BUSCA)); } catch (IOException e) { /* tenta o próximo */ }
            }
            long fim = System.currentTimeMillis() + espera;
            while (System.currentTimeMillis() < fim) {
                byte[] b = new byte[500];
                DatagramPacket d = new DatagramPacket(b, b.length);
                try { s.receive(d); } catch (SocketTimeoutException e) { break; }
                // confirma por HTTP: resposta UDP sozinha não garante que o firewall deixa enviar
                Pc p = ola(d.getAddress().getHostAddress(), 1500);
                if (p != null) { achados.add(p); break; }
            }
        } catch (IOException e) {
            // sem rede
        } finally {
            if (s != null) s.close();
        }
        return achados;
    }

    static List<InterfaceAddress> locais() {
        List<InterfaceAddress> r = new ArrayList<InterfaceAddress>();
        try {
            for (NetworkInterface n : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!n.isUp() || n.isLoopback()) continue;
                for (InterfaceAddress a : n.getInterfaceAddresses())
                    if (a.getAddress().getAddress().length == 4 && a.getAddress().isSiteLocalAddress()) r.add(a);
            }
        } catch (IOException e) { /* nada */ }
        return r;
    }

    Pc varrer(final String id) {
        final Pc[] achado = new Pc[1];
        for (InterfaceAddress a : locais()) {
            byte[] b = a.getAddress().getAddress();
            final String base = (b[0] & 255) + "." + (b[1] & 255) + "." + (b[2] & 255) + ".";
            ExecutorService ex = Executors.newFixedThreadPool(32);
            final CountDownLatch conta = new CountDownLatch(254);
            for (int i = 1; i < 255; i++) {
                final int n = i;
                ex.execute(new Runnable() {
                    public void run() {
                        try {
                            if (achado[0] == null) {
                                Pc p = ola(base + n, 700);
                                if (serve(p, id)) achado[0] = p;
                            }
                        } finally { conta.countDown(); }
                    }
                });
            }
            try { conta.await(20, TimeUnit.SECONDS); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            ex.shutdownNow();
            if (achado[0] != null) return achado[0];
        }
        return null;
    }

    // ------------ pedidos ------------
    /** Devolve a chave, ou null se o código está errado. */
    public String parear(String endereco, String codigo) throws IOException {
        Resposta r = pedir("POST", endereco, "/celular/parear?codigo=" + enc(codigo), null, new byte[0], 6000);
        return r.codigo == 200 ? campo(r.texto(), "chave") : null;
    }

    /** Último número usado no dia, segundo o PC. -1 = chave recusada. */
    public int oi(String endereco, String chave, String dia, int faltam) throws IOException {
        Resposta r = pedir("GET", endereco, "/celular/oi?dia=" + dia + "&faltam=" + faltam, chave, null, 4000);
        if (r.codigo == 401) return -1;
        if (r.codigo != 200) throw new IOException("oi " + r.codigo);
        apk = numero(r.texto(), "apk");
        String[] c = {"", "CD", "DVD", "LP"};
        for (int i = 0; i < c.length; i++) ultimos[i] = numero(r.texto(), "ultimo" + c[i]);
        return ultimos[0];
    }

    /** true só quando o PC confirmou que gravou exatamente estes bytes. */
    public boolean enviar(String endereco, String chave, String serie, String dia, int num, int versao, String hora, File f, int faltam) throws IOException {
        byte[] d = ler(f);
        String sha = sha(d);
        Resposta r = pedir("POST", endereco, "/celular/foto?dia=" + dia + "&num=" + num + "&versao=" + versao + "&serie=" + enc(serie)
                + "&hora=" + enc(hora) + "&sha=" + sha + "&faltam=" + faltam, chave, d, 45000);
        return r.codigo == 200 && sha.equals(campo(r.texto(), "sha"));
    }

    public boolean apagar(String endereco, String chave, String serie, String dia, int num, int versao) throws IOException {
        return pedir("POST", endereco, "/celular/apagar?dia=" + dia + "&num=" + num + "&versao=" + versao + "&serie=" + enc(serie), chave, new byte[0], 6000).codigo == 200;
    }

    public List<Situacao> situacao(String endereco, String chave, String serie, String dia) throws IOException {
        Resposta r = pedir("GET", endereco, "/celular/situacao?dia=" + dia + "&serie=" + enc(serie), chave, null, 6000);
        List<Situacao> l = new ArrayList<Situacao>();
        if (r.codigo != 200) return l;
        Matcher m = Pattern.compile("\\{\"num\": (\\d+), \"versao\": (\\d+), \"estado\": \"(\\w+)\", \"duvidas\": \\[(.*?)\\]\\}").matcher(r.texto());
        while (m.find()) {
            Situacao s = new Situacao();
            s.num = Integer.parseInt(m.group(1));
            s.versao = Integer.parseInt(m.group(2));
            s.estado = m.group(3);
            s.duvidas = m.group(4).replace("\"", "");
            l.add(s);
        }
        return l;
    }

    public byte[] mini(String endereco, String chave, String serie, String dia, int num) throws IOException {
        Resposta r = pedir("GET", endereco, "/celular/mini?dia=" + dia + "&num=" + num + "&serie=" + enc(serie), chave, null, 8000);
        return r.codigo == 200 ? r.corpo : null;
    }

    Resposta pedir(String metodo, String endereco, String caminho, String chave, byte[] corpo, int espera) throws IOException {
        HttpURLConnection c = ab.abrir(new URL("http://" + endereco + ":" + PORTA + caminho));
        try {
            c.setRequestMethod(metodo);
            c.setConnectTimeout(Math.min(espera, 3000));
            c.setReadTimeout(espera);
            c.setUseCaches(false);
            c.setInstanceFollowRedirects(false);
            c.setRequestProperty("Connection", "close");
            if (chave != null) c.setRequestProperty("X-Chave", chave);
            if (corpo != null) {
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type", "application/octet-stream");
                c.setFixedLengthStreamingMode(corpo.length);
                OutputStream o = c.getOutputStream();
                o.write(corpo);
                o.close();
            }
            Resposta r = new Resposta();
            r.codigo = c.getResponseCode();
            InputStream i = r.codigo >= 400 ? c.getErrorStream() : c.getInputStream();
            r.corpo = i == null ? new byte[0] : ler(i);
            return r;
        } finally {
            c.disconnect();
        }
    }

    // ------------ ajudas ------------
    static byte[] ler(InputStream i) throws IOException {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        byte[] b = new byte[65536];
        int n;
        try { while ((n = i.read(b)) > 0) o.write(b, 0, n); } finally { i.close(); }
        return o.toByteArray();
    }

    static byte[] ler(File f) throws IOException { return ler(new FileInputStream(f)); }

    static String enc(String s) throws IOException { return URLEncoder.encode(s == null ? "" : s, "UTF-8"); }

    static String sha(byte[] d) throws IOException {
        try {
            StringBuilder s = new StringBuilder();
            for (byte b : MessageDigest.getInstance("SHA-256").digest(d)) s.append(String.format("%02x", b & 255));
            return s.toString();
        } catch (java.security.NoSuchAlgorithmException e) { throw new IOException(e.toString()); }
    }

    static String campo(String j, String nome) {
        Matcher m = Pattern.compile("\"" + nome + "\"\\s*:\\s*\"([^\"]*)\"").matcher(j);
        return m.find() ? m.group(1) : null;
    }

    static int numero(String j, String nome) {
        Matcher m = Pattern.compile("\"" + nome + "\"\\s*:\\s*(\\d+)").matcher(j);
        return m.find() ? Integer.parseInt(m.group(1)) : 0;
    }
}
