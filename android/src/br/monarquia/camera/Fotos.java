package br.monarquia.camera;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.util.LruCache;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseAdapter;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.GridView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.File;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Fotos do dia: conferir, refazer (mesmo número) ou apagar. */
public class Fotos extends Activity {
    private Banco banco;
    private String dia;
    private List<Banco.Foto> lista = new ArrayList<Banco.Foto>();
    private TextView titulo, resumo, semFotos;
    private Button antes, depois, ordem;
    private Grade grade;
    private final Handler ui = new Handler();
    private ExecutorService leitor;
    private final LruCache<String, Bitmap> cache = new LruCache<String, Bitmap>(24 * 1024 * 1024) {
        @Override protected int sizeOf(String k, Bitmap b) { return b.getByteCount(); }
    };

    @Override protected void onCreate(Bundle s) {
        super.onCreate(s);
        banco = Banco.de(this);
        dia = s != null ? s.getString("dia") : Banco.hoje();
        leitor = Executors.newFixedThreadPool(2);
        LinearLayout raiz = new LinearLayout(this);
        raiz.setOrientation(LinearLayout.VERTICAL);
        LinearLayout topo = new LinearLayout(this);
        topo.setGravity(Gravity.CENTER_VERTICAL);
        int p = Ui.dp(this, 10);
        topo.setPadding(p, p, p, 0);
        Button volta = Ui.botao(this, "Câmera", Ui.VERMELHO);
        volta.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { finish(); } });
        topo.addView(volta);
        titulo = Ui.texto(this, "", 19, Ui.CLARO);
        titulo.setGravity(Gravity.CENTER);
        topo.addView(titulo, new LinearLayout.LayoutParams(0, -2, 1));
        antes = Ui.botao(this, "‹", Ui.CINZA);
        antes.setContentDescription("Dia anterior");
        depois = Ui.botao(this, "›", Ui.CINZA);
        depois.setContentDescription("Dia seguinte");
        antes.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { mover(1); } });
        depois.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { mover(-1); } });
        LinearLayout.LayoutParams q = new LinearLayout.LayoutParams(Ui.dp(this, 48), -2);
        topo.addView(antes, q);
        q = new LinearLayout.LayoutParams(Ui.dp(this, 48), -2);
        q.leftMargin = Ui.dp(this, 6);
        topo.addView(depois, q);
        raiz.addView(topo);
        resumo = Ui.texto(this, "", 15, Ui.FRACO);
        resumo.setPadding(Ui.dp(this, 14), p, Ui.dp(this, 14), p);
        LinearLayout faixa = new LinearLayout(this);
        faixa.setGravity(Gravity.CENTER_VERTICAL);
        faixa.setPadding(0, 0, p, 0);
        faixa.addView(resumo, new LinearLayout.LayoutParams(0, -2, 1));
        ordem = Ui.botao(this, "", Ui.CINZA);
        ordem.setTextSize(14);
        ordem.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                banco.pref.edit().putBoolean("antigas", !banco.pref.getBoolean("antigas", false)).apply();
                recarregar();
            }
        });
        faixa.addView(ordem);
        raiz.addView(faixa);
        GridView g = new GridView(this);
        g.setNumColumns(3);
        g.setHorizontalSpacing(Ui.dp(this, 4));
        g.setVerticalSpacing(Ui.dp(this, 4));
        g.setPadding(Ui.dp(this, 4), 0, Ui.dp(this, 4), Ui.dp(this, 20));
        g.setClipToPadding(false);
        grade = new Grade();
        g.setAdapter(grade);
        FrameLayout meio = new FrameLayout(this);
        meio.addView(g, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout vazio = new LinearLayout(this);
        vazio.setOrientation(LinearLayout.VERTICAL);
        vazio.setGravity(Gravity.CENTER);
        vazio.setPadding(p, 0, p, Ui.dp(this, 48));
        ImageView logo = new ImageView(this);
        logo.setImageResource(R.drawable.logo);
        logo.setContentDescription("Sebo Monarquia");
        vazio.addView(logo, new LinearLayout.LayoutParams(-1, Ui.dp(this, 210)));
        semFotos = Ui.texto(this, "", 16, Ui.FRACO);
        semFotos.setGravity(Gravity.CENTER);
        semFotos.setPadding(0, Ui.dp(this, 20), 0, 0);
        vazio.addView(semFotos);
        meio.addView(vazio, new FrameLayout.LayoutParams(-1, -1));
        g.setEmptyView(vazio);
        raiz.addView(meio, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(raiz);
    }

    @Override protected void onSaveInstanceState(Bundle b) { super.onSaveInstanceState(b); b.putString("dia", dia); }
    @Override protected void onResume() { super.onResume(); ui.post(relogio); }
    @Override protected void onPause() { ui.removeCallbacks(relogio); super.onPause(); }
    @Override protected void onDestroy() { leitor.shutdownNow(); super.onDestroy(); }

    private final Runnable relogio = new Runnable() {
        public void run() {
            recarregar();
            new Thread(new Runnable() { public void run() { Envio.rodar(getApplicationContext(), false); } }).start();
            ui.postDelayed(this, 3000);
        }
    };

    private void mover(int d) {
        List<String> l = banco.dias();
        if (!l.contains(Banco.hoje())) l.add(0, Banco.hoje());
        int i = l.indexOf(dia) + d;
        if (i >= 0 && i < l.size()) { dia = l.get(i); recarregar(); }
    }

    private void recarregar() {
        lista = banco.doDia(dia);                 // vem da mais nova para a mais antiga
        boolean antigas = banco.pref.getBoolean("antigas", false);
        if (antigas) java.util.Collections.reverse(lista);
        ordem.setText(antigas ? "Antigas primeiro" : "Novas primeiro");
        int no = 0, duv = 0;
        for (Banco.Foto f : lista) { if (f.estado == Banco.ENVIADA) no++; if (rever(f)) duv++; }
        titulo.setText(dia.equals(Banco.hoje()) ? "Hoje" : dia.substring(8) + "/" + dia.substring(5, 7));
        resumo.setText(lista.isEmpty() ? Ui.situacao(this) : lista.size() + (lista.size() == 1 ? " tirada, " : " tiradas, ") + no + " no PC"
                + (duv > 0 ? ", " + duv + " para conferir" : "") + "\n" + Ui.situacao(this));
        ordem.setVisibility(lista.isEmpty() ? View.GONE : View.VISIBLE);
        semFotos.setText("Nenhuma foto neste dia." + (dia.equals(Banco.hoje()) ? "\nToque em Câmera para começar." : ""));
        List<String> l = banco.dias();
        if (!l.contains(Banco.hoje())) l.add(0, Banco.hoje());
        int i = l.indexOf(dia);
        antes.setEnabled(i < l.size() - 1);
        depois.setEnabled(i > 0);
        antes.setAlpha(antes.isEnabled() ? 1 : .3f);
        depois.setAlpha(depois.isEnabled() ? 1 : .3f);
        grade.notifyDataSetChanged();
    }

    static boolean rever(Banco.Foto f) { return f.estado == Banco.ENVIADA && ("duvida".equals(f.pc) || "falhou".equals(f.pc)); }

    private void abrir(final Banco.Foto f) {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        final ImageView v = new ImageView(this);
        v.setAdjustViewBounds(true);
        v.setMaxHeight(getResources().getDisplayMetrics().heightPixels / 2);
        l.addView(v);
        String t = f.estado == Banco.ESPERANDO ? "Esperando para ir ao PC." : rever(f) ? "O PC pediu para conferir: " + f.duvidas + "." : "Já está no PC.";
        TextView x = Ui.texto(this, t, 16, Ui.CLARO);
        x.setPadding(Ui.dp(this, 24), Ui.dp(this, 14), Ui.dp(this, 24), 0);
        l.addView(x);
        new AlertDialog.Builder(this).setTitle("Foto " + f.nome()).setView(l)
                .setPositiveButton("Refazer", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        startActivity(new Intent(Fotos.this, Camera.class).putExtra("refazer", f.num).putExtra("dia", f.dia).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP));
                    }
                }).setNegativeButton("Fechar", null)
                .setNeutralButton("Apagar", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        new AlertDialog.Builder(Fotos.this).setTitle("Apagar a foto " + f.nome() + "?")
                                .setMessage("Ela sai do celular e do PC. As outras fotos mantêm os números.")
                                .setPositiveButton("Apagar", new DialogInterface.OnClickListener() { public void onClick(DialogInterface e, int k) { banco.apagar(f); recarregar(); } })
                                .setNegativeButton("Cancelar", null).show();
                    }
                }).show();
        final File a = banco.mini(f).exists() ? banco.mini(f) : banco.arquivo(f);
        leitor.execute(new Runnable() {
            public void run() { final Bitmap b = Ui.mini(a, 900); ui.post(new Runnable() { public void run() { v.setImageBitmap(b); } }); }
        });
    }

    private class Grade extends BaseAdapter {
        public int getCount() { return lista.size(); }
        public Object getItem(int i) { return lista.get(i); }
        public long getItemId(int i) { return lista.get(i).num; }

        public View getView(int i, View v, ViewGroup pai) {
            FrameLayout q = (FrameLayout) v;
            if (q == null) {
                q = new FrameLayout(Fotos.this) {
                    @Override protected void onMeasure(int w, int h) { super.onMeasure(w, View.MeasureSpec.makeMeasureSpec(View.MeasureSpec.getSize(w), View.MeasureSpec.EXACTLY)); }
                };
                q.setBackgroundColor(Ui.CINZA);
                ImageView m = new ImageView(Fotos.this);
                m.setScaleType(ImageView.ScaleType.CENTER_CROP);
                q.addView(m, new FrameLayout.LayoutParams(-1, -1));
                TextView n = Ui.texto(Fotos.this, "", 16, Color.WHITE);
                n.setBackgroundColor(0xB3000000);
                n.setPadding(Ui.dp(Fotos.this, 7), Ui.dp(Fotos.this, 2), Ui.dp(Fotos.this, 7), Ui.dp(Fotos.this, 2));
                q.addView(n, new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.START));
                TextView e = Ui.texto(Fotos.this, "", 13, Color.BLACK);
                e.setGravity(Gravity.CENTER);
                q.addView(e, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
            }
            final Banco.Foto f = lista.get(i);
            final ImageView m = (ImageView) q.getChildAt(0);
            ((TextView) q.getChildAt(1)).setText(f.nome());
            TextView e = (TextView) q.getChildAt(2);
            boolean rever = rever(f);
            e.setVisibility(f.estado == Banco.ESPERANDO || rever ? View.VISIBLE : View.GONE);
            e.setText(rever ? "Conferir" : "Esperando o PC");
            e.setBackgroundColor(rever ? Ui.AMARELO : Ui.FRACO);
            final File a = banco.mini(f).exists() ? banco.mini(f) : banco.arquivo(f);
            final String k = a.getName();
            m.setTag(k);
            Bitmap b = cache.get(k);
            m.setImageBitmap(b);
            if (b == null && !leitor.isShutdown()) leitor.execute(new Runnable() {
                public void run() {
                    final Bitmap n = Ui.mini(a, 260);
                    if (n == null) return;
                    cache.put(k, n);
                    ui.post(new Runnable() { public void run() { if (k.equals(m.getTag())) m.setImageBitmap(n); } });
                }
            });
            q.setOnClickListener(new View.OnClickListener() { public void onClick(View z) { abrir(f); } });
            return q;
        }
    }
}
