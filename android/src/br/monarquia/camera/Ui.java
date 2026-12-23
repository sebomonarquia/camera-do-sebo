package br.monarquia.camera;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.graphics.drawable.GradientDrawable;
import android.media.ExifInterface;
import android.text.InputFilter;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.File;
import java.io.IOException;

/** Peças de tela usadas nas duas janelas. */
class Ui {
    static final int VERMELHO = 0xFFC43C3C, CINZA = 0xFF2A2726, VERDE = 0xFF3FA868, AMARELO = 0xFFF0B429, CLARO = 0xFFF2EDE8, FRACO = 0xFFB5ACA4;

    static int dp(Context c, float v) { return Math.round(v * c.getResources().getDisplayMetrics().density); }

    static TextView texto(Context c, String t, float sp, int cor) {
        TextView v = new TextView(c);
        v.setText(t);
        v.setTextSize(sp);
        v.setTextColor(cor);
        return v;
    }

    static GradientDrawable fundo(Context c, int cor, float raio) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(cor);
        g.setCornerRadius(dp(c, raio));
        return g;
    }

    static Button botao(Context c, String t, int cor) {
        Button b = new Button(c);
        b.setText(t);
        b.setAllCaps(false);
        b.setTextSize(16);
        b.setTextColor(CLARO);
        b.setBackground(fundo(c, cor, 10));
        b.setStateListAnimator(null);
        b.setMinHeight(dp(c, 48));
        b.setMinimumHeight(dp(c, 48));
        b.setPadding(dp(c, 14), 0, dp(c, 14), 0);
        return b;
    }

    static void aviso(Context c, String t) { Toast.makeText(c, t, Toast.LENGTH_LONG).show(); }

    /** Miniatura leve e em pé, respeitando o giro que alguns celulares só anotam no arquivo. */
    static Bitmap mini(File f, int lado) {
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(f.getPath(), o);
        if (o.outWidth <= 0) return null;
        o.inSampleSize = 1;
        while (Math.max(o.outWidth, o.outHeight) / (o.inSampleSize * 2) >= lado) o.inSampleSize *= 2;
        o.inJustDecodeBounds = false;
        o.inPreferredConfig = Bitmap.Config.RGB_565;
        Bitmap b;
        try { b = BitmapFactory.decodeFile(f.getPath(), o); } catch (OutOfMemoryError e) { return null; }
        if (b == null) return null;
        int g = 0;
        try {
            int e = new ExifInterface(f.getPath()).getAttributeInt(ExifInterface.TAG_ORIENTATION, 1);
            g = e == 6 ? 90 : e == 3 ? 180 : e == 8 ? 270 : 0;
        } catch (IOException e) { /* sem anotação */ }
        if (g == 0) return b;
        Matrix m = new Matrix();
        m.postRotate(g);
        return Bitmap.createBitmap(b, 0, 0, b.getWidth(), b.getHeight(), m, true);
    }

    static String situacao(Context c) {
        int n = Banco.de(c).esperando();
        String fila = n == 0 ? "" : n == 1 ? "1 foto esperando" : n + " fotos esperando";
        switch (Envio.situacao) {
            case Envio.LIGADO: return n == 0 ? "Tudo no PC" : "Enviando: " + n + (n == 1 ? " falta" : " faltam");
            case Envio.SEM_CODIGO: return n == 0 ? "Toque para ligar ao PC" : fila + ". Toque para ligar ao PC";
            case Envio.SEM_WIFI: return n == 0 ? "Sem Wi-Fi" : fila + " o Wi-Fi";
            case Envio.SEM_PC: return n == 0 ? "PC desligado" : fila + " o PC";
            default: return n == 0 ? "Procurando o PC" : fila;
        }
    }

    static int cor(Context c) {
        if (Envio.situacao == Envio.LIGADO) return VERDE;
        return Envio.situacao == Envio.SEM_CODIGO || Banco.de(c).esperando() > 0 ? AMARELO : FRACO;
    }

    // ------------ ligar ao PC ------------
    static void ligar(final Activity a, final Runnable depois) {
        final AlertDialog espera = new AlertDialog.Builder(a).setTitle("Procurando o PC")
                .setMessage("Deixe o programa Câmera do Sebo aberto no computador, com o celular no mesmo Wi-Fi.").setNegativeButton("Cancelar", null).create();
        espera.show();
        new Thread(new Runnable() {
            public void run() {
                Rede r = Envio.rede(a);
                final boolean wifi = r != null;
                final Rede.Pc pc = wifi ? r.procurar(null, null, true) : null;
                a.runOnUiThread(new Runnable() {
                    public void run() {
                        if (a.isFinishing() || !espera.isShowing()) return;
                        espera.dismiss();
                        if (pc != null) codigo(a, pc, depois);
                        else naoAchei(a, wifi, depois);
                    }
                });
            }
        }).start();
    }

    private static void naoAchei(final Activity a, boolean wifi, final Runnable depois) {
        AlertDialog.Builder b = new AlertDialog.Builder(a).setTitle(wifi ? "Não achei o PC" : "O celular está sem Wi-Fi")
                .setMessage(wifi ? "Confira se o programa está aberto no PC e se os dois usam o mesmo roteador. Rede de visitantes não funciona.\n\nSe estiver tudo certo, digite o endereço que aparece no painel do PC."
                        : "Ligue o Wi-Fi e entre na mesma rede do computador. Você pode continuar fotografando: as fotos ficam guardadas.")
                .setPositiveButton("Procurar de novo", new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) { ligar(a, depois); } })
                .setNegativeButton("Agora não", null);
        if (wifi) b.setNeutralButton("Digitar endereço", new DialogInterface.OnClickListener() {
            public void onClick(DialogInterface d, int w) {
                perguntar(a, "Endereço do PC", "Exemplo: 192.168.0.15", "Continuar", InputType.TYPE_CLASS_PHONE, 15, new Resposta() {
                    public void dizer(final String t) {
                        new Thread(new Runnable() {
                            public void run() {
                                Rede r = Envio.rede(a);
                                final Rede.Pc pc = r == null || !t.matches("[0-9.]{7,15}") ? null : r.ola(t, 4000);
                                a.runOnUiThread(new Runnable() { public void run() { if (a.isFinishing()) return; if (pc != null) codigo(a, pc, depois); else naoAchei(a, true, depois); } });
                            }
                        }).start();
                    }
                });
            }
        });
        b.show();
    }

    private static void codigo(final Activity a, final Rede.Pc pc, final Runnable depois) {
        perguntar(a, "Achei: " + pc.nome, "Digite o código de 6 números que aparece no painel do PC", "Ligar", InputType.TYPE_CLASS_NUMBER, 6, new Resposta() {
            public void dizer(final String t) {
                new Thread(new Runnable() {
                    public void run() {
                        String k = null;
                        boolean rede = true;
                        try {
                            Rede r = Envio.rede(a);
                            if (r != null) k = r.parear(pc.endereco, t);
                        } catch (IOException e) { rede = false; }
                        final String chave = k;
                        final boolean ok = rede;
                        if (chave != null) {
                            Banco.de(a).pref.edit().putString("chave", chave).putString("pc", pc.id).putString("nome", pc.nome).putString("endereco", pc.endereco).commit();
                            Envio.estado(Envio.PROCURANDO);
                        }
                        a.runOnUiThread(new Runnable() {
                            public void run() {
                                if (a.isFinishing()) return;
                                if (chave != null) { aviso(a, "Ligado ao PC " + pc.nome); depois.run(); }
                                else if (ok) { aviso(a, "Código errado. Confira no painel do PC."); codigo(a, pc, depois); }
                                else { aviso(a, "O PC não respondeu. Tente de novo."); naoAchei(a, true, depois); }
                            }
                        });
                    }
                }).start();
            }
        });
    }

    interface Resposta { void dizer(String t); }

    private static void perguntar(final Activity a, String titulo, String dica, String sim, int tipo, int max, final Resposta r) {
        LinearLayout l = new LinearLayout(a);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(dp(a, 24), dp(a, 8), dp(a, 24), 0);
        l.addView(texto(a, dica, 16, CLARO));
        final EditText e = new EditText(a);
        e.setInputType(tipo);
        e.setTextSize(26);
        e.setSingleLine();
        e.setGravity(Gravity.CENTER);
        e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(max)});
        l.addView(e);
        AlertDialog d = new AlertDialog.Builder(a).setTitle(titulo).setView(l).setNegativeButton("Cancelar", null)
                .setPositiveButton(sim, new DialogInterface.OnClickListener() { public void onClick(DialogInterface x, int w) { r.dizer(e.getText().toString().trim()); } }).create();
        d.getWindow().setSoftInputMode(android.view.WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE);
        d.show();
        e.requestFocus();
    }
}
