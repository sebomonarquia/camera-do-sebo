package br.monarquia.camera;

import android.content.ContentValues;
import android.content.Context;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.UUID;

/** Fotos guardadas no celular. O número nasce aqui e nunca muda; apagou, fica o buraco. */
class Banco extends SQLiteOpenHelper {
    /** Categorias. O livro usa o número simples; CD, DVD e LP têm várias fotos por item e cabem no mesmo campo:
     *  categoria * 1.000.000 + item * 100 + letra (1000201 = CD002-A). O PC usa a mesma conta (acervo.py). */
    static final int LIVRO = 0, CD = 1, DVD = 2, LP = 3, MILHAO = 1000000, LETRAS = 26;
    static final String[] SIGLAS = {"L", "CD", "DVD", "LP"};

    static int codigo(int cat, int item, int letra) { return cat == LIVRO ? item : cat * MILHAO + item * 100 + letra; }
    static int categoria(int num) { return num / MILHAO; }
    static int item(int num) { return num < MILHAO ? num : num % MILHAO / 100; }
    static int letra(int num) { return num < MILHAO ? 0 : num % 100; }

    /** L001, CD001-A. Sem letra (CD001) é o item inteiro. */
    static String nome(int num) {
        return SIGLAS[categoria(num)] + String.format(Locale.US, "%03d", item(num)) + (letra(num) > 0 ? "-" + (char) (64 + letra(num)) : "");
    }

    static String chaveUltimo(int cat, String dia) { return "ultimo" + (cat == LIVRO ? "" : SIGLAS[cat]) + "_" + dia; }

    static final int ESPERANDO = 0, ENVIADA = 1, APAGAR = 2, APAGADA = 3;
    private static Banco um;
    final Context c;
    final SharedPreferences pref;
    final File pasta;

    static synchronized Banco de(Context c) {
        if (um == null) um = new Banco(c.getApplicationContext());
        return um;
    }

    private Banco(Context c) {
        super(c, "fotos.db", null, 1);
        this.c = c;
        pref = c.getSharedPreferences("sebo", Context.MODE_PRIVATE);
        pasta = new File(c.getFilesDir(), "fotos");
        pasta.mkdirs();
        if (!pref.contains("serie")) pref.edit().putString("serie", UUID.randomUUID().toString().substring(0, 13)).commit();
    }

    @Override public void onCreate(SQLiteDatabase d) {
        d.execSQL("CREATE TABLE fotos(dia TEXT,num INTEGER,versao INTEGER,hora TEXT,estado INTEGER,pc TEXT,duvidas TEXT,PRIMARY KEY(dia,num))");
    }

    @Override public void onUpgrade(SQLiteDatabase d, int a, int b) { }

    static class Foto {
        String dia, hora, pc, duvidas, ordem;
        int num, versao, estado;
        String nome() { return Banco.nome(num); }
    }

    static String hoje() { return new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date()); }

    File arquivo(Foto f) { return new File(pasta, f.dia + "_" + f.num + "_" + f.versao + ".jpg"); }

    File mini(Foto f) { return new File(pasta, f.dia + "_" + f.num + "_" + f.versao + ".mini"); }

    private int maior(String dia, int de, int ate) {
        Cursor k = getReadableDatabase().rawQuery("SELECT COALESCE(MAX(num),0) FROM fotos WHERE dia=? AND num>=" + de + " AND num<" + ate, new String[]{dia});
        k.moveToFirst();
        int n = k.getInt(0);
        k.close();
        return n;
    }

    /** O item seguinte da categoria: depois do último deste celular e do último que o PC conhece. */
    synchronized int proximo(String dia, int cat) {
        return Math.max(item(maior(dia, cat * MILHAO, (cat + 1) * MILHAO)), pref.getInt(chaveUltimo(cat, dia), 0)) + 1;
    }

    /** Letra da próxima foto deste item. Foto apagada não devolve a letra. */
    synchronized int proximaLetra(String dia, int cat, int item) { return letra(maior(dia, codigo(cat, item, 0), codigo(cat, item, 0) + 100)) + 1; }

    /** Quantos itens da categoria há no dia. */
    int itens(String dia, int cat) {
        java.util.Set<Integer> l = new java.util.HashSet<Integer>();
        for (Foto f : lista("dia=? AND estado<2 AND num>=" + cat * MILHAO + " AND num<" + (cat + 1) * MILHAO, new String[]{dia}, "num")) l.add(item(f.num));
        return l.size();
    }

    /** Fotos que o item tem agora. */
    int fotosDoItem(String dia, int cat, int item) { return contar("dia=? AND estado<2 AND num>" + codigo(cat, item, 0) + " AND num<" + (codigo(cat, item, 0) + 100), dia); }

    /** Primeiro a foto inteira no disco, só depois o registro. refazer = número existente, ou 0.
     *  item = item aberto em diaItem, que recebe mais uma foto; 0 começa o seguinte. */
    synchronized Foto guardar(byte[] jpeg, Date quando, int refazer, String diaRefazer, int cat, int item, String diaItem) throws IOException {
        Foto f = new Foto();
        f.hora = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS", Locale.US).format(quando);
        Foto antiga = refazer > 0 ? achar(diaRefazer, refazer) : null;
        if (antiga != null) {
            f.dia = antiga.dia;
            f.num = antiga.num;
            f.versao = antiga.versao + 1;
        } else {
            f.dia = f.hora.substring(0, 10);
            int i = cat != LIVRO && item > 0 && f.dia.equals(diaItem) ? item : proximo(f.dia, cat);
            int letra = cat == LIVRO ? 0 : proximaLetra(f.dia, cat, i);
            if (letra > LETRAS) throw new IOException("item cheio");
            f.num = codigo(cat, i, letra);
            f.versao = 1;
        }
        File destino = arquivo(f), tmp = new File(pasta, "gravando.tmp");
        FileOutputStream o = new FileOutputStream(tmp);
        try {
            o.write(jpeg);
            o.flush();
            o.getFD().sync();
        } finally { o.close(); }
        if (tmp.length() != jpeg.length || !tmp.renameTo(destino)) throw new IOException("sem espaço");
        ContentValues v = new ContentValues();
        v.put("dia", f.dia);
        v.put("num", f.num);
        v.put("versao", f.versao);
        v.put("hora", f.hora);
        v.put("estado", ESPERANDO);
        v.put("pc", "");
        v.put("duvidas", "");
        if (getWritableDatabase().replace("fotos", null, v) < 0) throw new IOException("registro");
        if (antiga != null) { arquivo(antiga).delete(); mini(antiga).delete(); }
        return f;
    }

    Foto achar(String dia, int num) {
        List<Foto> l = lista("dia=? AND num=?", new String[]{dia, "" + num}, "num");
        return l.isEmpty() ? null : l.get(0);
    }

    /** Da mais nova para a mais antiga. As categorias se encaixam pela hora, mas dentro de cada uma vale o número:
     *  foto refeita usa a hora da seguinte, para não sair do lugar. */
    List<Foto> doDia(String dia) {
        List<Foto> l = lista("dia=? AND estado<2", new String[]{dia}, "num DESC");
        String h = "";
        int cat = -1;
        for (Foto f : l) {
            if (categoria(f.num) != cat) { cat = categoria(f.num); h = "~"; }
            if (f.hora.compareTo(h) < 0) h = f.hora;
            f.ordem = h;
        }
        java.util.Collections.sort(l, new java.util.Comparator<Foto>() { public int compare(Foto a, Foto b) { return b.ordem.compareTo(a.ordem); } });
        return l;
    }

    /** Em ordem de foto, para o PC receber na sequência. */
    List<Foto> pendentes() { return lista("estado=0 OR estado=2", null, "dia,num"); }

    synchronized List<Foto> lista(String onde, String[] args, String ordem) {
        List<Foto> l = new ArrayList<Foto>();
        Cursor k = getReadableDatabase().query("fotos", null, onde, args, null, null, ordem);
        while (k.moveToNext()) {
            Foto f = new Foto();
            f.dia = k.getString(0);
            f.num = k.getInt(1);
            f.versao = k.getInt(2);
            f.hora = k.getString(3);
            f.estado = k.getInt(4);
            f.pc = k.getString(5);
            f.duvidas = k.getString(6);
            l.add(f);
        }
        k.close();
        return l;
    }

    synchronized int contar(String onde, String... args) {
        Cursor k = getReadableDatabase().rawQuery("SELECT COUNT(*) FROM fotos WHERE " + onde, args);
        k.moveToFirst();
        int n = k.getInt(0);
        k.close();
        return n;
    }

    int esperando() { return contar("estado=0"); }

    List<String> dias() {
        List<String> l = new ArrayList<String>();
        Cursor k = getReadableDatabase().rawQuery("SELECT DISTINCT dia FROM fotos WHERE estado<2 ORDER BY dia DESC", null);
        while (k.moveToNext()) l.add(k.getString(0));
        k.close();
        return l;
    }

    /** Só muda se a foto ainda é a mesma versão e ninguém mandou apagar no meio do envio. */
    synchronized void mudar(Foto f, int de, int para) {
        ContentValues v = new ContentValues();
        v.put("estado", para);
        getWritableDatabase().update("fotos", v, "dia=? AND num=? AND versao=? AND estado=?", new String[]{f.dia, "" + f.num, "" + f.versao, "" + de});
    }

    synchronized void apagar(Foto f) {
        ContentValues v = new ContentValues();
        v.put("estado", APAGAR);
        getWritableDatabase().update("fotos", v, "dia=? AND num=?", new String[]{f.dia, "" + f.num});
        arquivo(f).delete();
        mini(f).delete();
    }

    synchronized void situacao(String dia, Rede.Situacao s) {
        ContentValues v = new ContentValues();
        v.put("pc", s.estado);
        v.put("duvidas", s.duvidas);
        getWritableDatabase().update("fotos", v, "dia=? AND num=? AND versao=?", new String[]{dia, "" + s.num, "" + s.versao});
    }

    /** Fotos já confirmadas pelo PC saem do celular depois de 3 dias. As que esperam envio ficam sempre. */
    void limpar() {
        String limite = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date(System.currentTimeMillis() - 3L * 86400000L));
        for (Foto f : lista("estado=1 AND dia<?", new String[]{limite}, "num")) { arquivo(f).delete(); mini(f).delete(); }
        getWritableDatabase().delete("fotos", "(estado=1 OR estado=3) AND dia<?", new String[]{limite});
    }
}
