package br.monarquia.camera;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ImageFormat;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.SurfaceTexture;
import android.hardware.camera2.CameraAccessException;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.CameraManager;
import android.hardware.camera2.CaptureFailure;
import android.hardware.camera2.CaptureRequest;
import android.hardware.camera2.CaptureResult;
import android.hardware.camera2.TotalCaptureResult;
import android.hardware.camera2.params.MeteringRectangle;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.Image;
import android.media.ImageReader;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Vibrator;
import android.provider.Settings;
import android.util.Range;
import android.util.Size;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.OrientationEventListener;
import android.view.Surface;
import android.view.TextureView;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.Date;

/** Tela principal: um toque, uma foto. Livro tem uma foto; CD, DVD e LP têm quantas quiser, até "Próximo item". */
public class Camera extends Activity {
    static final String[] UM = {"Livro", "CD", "DVD", "LP"}, VARIOS = {"livros", "CDs", "DVDs", "LPs"};
    static final int[] ICONES = {R.drawable.livro, R.drawable.cd, R.drawable.dvd, R.drawable.lp};
    /** Fotos de costume de cada item; depois delas vem "Foto extra". */
    static final String[][] COSTUME = {{}, {"capa", "verso", "aberto com o disco"}, {"capa", "verso", "aberto com os discos"}, {"capa", "verso", "lado A", "lado B"}};
    private Banco banco;
    private TextureView tela;
    private Moldura moldura;
    private TextView numero, situacao, dica, agora, sub;
    private ImageView ultima;
    private View disparo;
    private Button cancelar, proximo;
    private final LinearLayout[] categorias = new LinearLayout[4];
    private LinearLayout linha, base, grade, textos, recado;
    private int cat;                           // categoria escolhida; volta para Livro quando o app é fechado
    private int item;                          // item aberto (CD, DVD, LP); 0 = o próximo clique começa outro
    private String diaItem = "";
    private final Handler ui = new Handler();
    private HandlerThread fio;
    private Handler cam;

    private CameraDevice aparelho;
    private CameraCaptureSession sessao;
    private CameraCharacteristics dados;
    private CaptureRequest.Builder previa;
    private ImageReader leitor;
    private Surface superficie;
    private Size tamPrevia;
    private boolean abrindo, visivel;
    private volatile boolean ocupado;
    private int tentativas;
    private int refazer;
    private String diaRefazer;
    private volatile Date quando;
    private volatile int alvo;                 // número a refazer, fixado no instante do clique
    private volatile String alvoDia, alvoDiaItem;
    private volatile int alvoCat, alvoItem;
    private boolean pediuPermissao;
    private int menor;                        // quantas vezes a prévia precisou diminuir
    private OrientationEventListener giro;
    private volatile boolean enviando;
    private MeteringRectangle foco;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        banco = Banco.de(this);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (b != null) {                       // só o Android recriando a tela; app fechado começa em Livro
            cat = b.getInt("cat");
            item = b.getInt("item");
            diaItem = b.getString("diaItem", "");
        }
        montar();
        if (b == null) ler(getIntent());        // tela recriada pelo Android não repete o Refazer
        giro = new OrientationEventListener(this) {
            @Override public void onOrientationChanged(int g) {
                boolean torto = g != ORIENTATION_UNKNOWN && ((g > 55 && g < 125) || (g > 235 && g < 305));
                dica.setVisibility(torto ? View.VISIBLE : View.GONE);
            }
        };
        Envio.agendar(this, false);
    }

    @Override protected void onSaveInstanceState(Bundle b) {
        super.onSaveInstanceState(b);
        b.putInt("cat", cat);
        b.putInt("item", item);
        b.putString("diaItem", diaItem);
    }

    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); setIntent(i); ler(i); }

    private void ler(Intent i) {
        refazer = i.getIntExtra("refazer", 0);
        diaRefazer = i.getStringExtra("dia");
        i.removeExtra("refazer");
        atualizar();
    }

    // ------------ tela ------------
    private void montar() {
        LinearLayout raiz = new LinearLayout(this);
        raiz.setOrientation(LinearLayout.VERTICAL);
        raiz.setBackgroundColor(Color.BLACK);

        LinearLayout topo = new LinearLayout(this);
        topo.setGravity(Gravity.CENTER_VERTICAL);
        topo.setPadding(Ui.dp(this, 16), Ui.dp(this, 4), Ui.dp(this, 6), Ui.dp(this, 4));
        numero = Ui.texto(this, "", 25, Color.WHITE);
        numero.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        numero.setIncludeFontPadding(false);
        numero.setSingleLine();
        topo.addView(numero);                  // o número nunca é cortado; o aviso ao lado ocupa o que sobra
        situacao = Ui.texto(this, "", 14, Ui.FRACO);
        situacao.setGravity(Gravity.CENTER);
        situacao.setBackground(Ui.fundo(this, Ui.CINZA, 20));
        situacao.setPadding(Ui.dp(this, 12), Ui.dp(this, 4), Ui.dp(this, 12), Ui.dp(this, 4));
        situacao.setMinHeight(Ui.dp(this, 44));
        situacao.setMaxWidth(Ui.dp(this, 170));
        situacao.setMaxLines(3);
        situacao.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                if (banco.pref.getString("chave", "").length() == 0) Ui.ligar(Camera.this, new Runnable() { public void run() { enviar(); } });
                else if (temNova()) nova();
                else { enviar(); opcoes(); }
            }
        });
        FrameLayout resto = new FrameLayout(this);
        resto.setPadding(Ui.dp(this, 10), 0, 0, 0);
        resto.addView(situacao, new FrameLayout.LayoutParams(-2, -2, Gravity.END | Gravity.CENTER_VERTICAL));
        topo.addView(resto, new LinearLayout.LayoutParams(0, -2, 1));
        ImageView ajustes = new ImageView(this);
        ajustes.setImageResource(R.drawable.ajustes);
        ajustes.setScaleType(ImageView.ScaleType.CENTER);
        ajustes.setContentDescription("Ajustes");
        ajustes.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { ajustes(); } });
        topo.addView(ajustes, new LinearLayout.LayoutParams(Ui.dp(this, 48), Ui.dp(this, 48)));
        raiz.addView(topo);

        final FrameLayout quadro = new FrameLayout(this) {
            // sempre 3:4, sem esticar a imagem
            @Override protected void onMeasure(int w, int h) {
                int lw = MeasureSpec.getSize(w), lh = MeasureSpec.getSize(h);
                if (lw * 4 / 3 > lh) lw = lh * 3 / 4; else lh = lw * 4 / 3;
                super.onMeasure(MeasureSpec.makeMeasureSpec(lw, MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(lh, MeasureSpec.EXACTLY));
            }
        };
        tela = new TextureView(this);
        quadro.addView(tela, new FrameLayout.LayoutParams(-1, -1));
        moldura = new Moldura();
        quadro.addView(moldura, new FrameLayout.LayoutParams(-1, -1));
        dica = Ui.texto(this, "Segure o celular em pé", 17, Color.BLACK);
        dica.setBackground(Ui.fundo(this, Ui.AMARELO, 10));
        dica.setPadding(Ui.dp(this, 14), Ui.dp(this, 8), Ui.dp(this, 14), Ui.dp(this, 8));
        dica.setVisibility(View.GONE);
        quadro.addView(dica, new FrameLayout.LayoutParams(-2, -2, Gravity.CENTER));
        recado = new LinearLayout(this);
        recado.setGravity(Gravity.CENTER_VERTICAL);
        recado.setBackground(Ui.fundo(this, Ui.CLARO, 10));
        recado.setPadding(Ui.dp(this, 14), Ui.dp(this, 8), Ui.dp(this, 8), Ui.dp(this, 8));
        recado.setVisibility(View.GONE);
        recado.setClickable(true);             // o toque aqui não muda o foco da câmera
        recado.addView(Ui.texto(this, "", 15, Ui.CINZA), new LinearLayout.LayoutParams(0, -2, 1));
        recado.addView(Ui.botao(this, "Voltar", Ui.CINZA));
        FrameLayout.LayoutParams rp = new FrameLayout.LayoutParams(-1, -2, Gravity.TOP);
        rp.setMargins(Ui.dp(this, 10), Ui.dp(this, 10), Ui.dp(this, 10), 0);
        quadro.addView(recado, rp);
        FrameLayout meio = new FrameLayout(this);
        meio.addView(quadro, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
        ((FrameLayout.LayoutParams) quadro.getLayoutParams()).width = -2;
        ((FrameLayout.LayoutParams) quadro.getLayoutParams()).height = -2;
        raiz.addView(meio, new LinearLayout.LayoutParams(-1, 0, 1));
        tela.setOnTouchListener(new View.OnTouchListener() {
            public boolean onTouch(View v, MotionEvent e) {
                if (e.getAction() == MotionEvent.ACTION_UP) focar(e.getX() / v.getWidth(), e.getY() / v.getHeight());
                return true;
            }
        });

        // linha do item: última foto, o que falta e "Próximo item"
        linha = new LinearLayout(this);
        linha.setGravity(Gravity.CENTER_VERTICAL);
        linha.setPadding(Ui.dp(this, 14), Ui.dp(this, 8), Ui.dp(this, 14), 0);
        ultima = new ImageView(this);
        ultima.setScaleType(ImageView.ScaleType.CENTER_CROP);
        ultima.setBackground(Ui.fundo(this, Ui.CINZA, 10));
        ultima.setClipToOutline(true);
        ultima.setContentDescription("Ver as fotos de hoje");
        ultima.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { startActivity(new Intent(Camera.this, Fotos.class)); } });
        textos = new LinearLayout(this);
        textos.setOrientation(LinearLayout.VERTICAL);
        textos.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 12), 0);
        agora = Ui.texto(this, "", 15, Color.WHITE);
        agora.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        sub = Ui.texto(this, "", 14, Ui.FRACO);
        textos.addView(agora);
        textos.addView(sub);
        proximo = Ui.botao(this, "Próximo item", Ui.CINZA);
        proximo.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { proximoItem(); } });
        cancelar = Ui.botao(this, "Cancelar", Ui.CINZA);
        cancelar.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { refazer = 0; atualizar(); } });
        raiz.addView(linha);

        // embaixo: as quatro categorias e o botão de foto, com distância entre eles
        base = new LinearLayout(this);
        base.setGravity(Gravity.CENTER_VERTICAL);
        base.setPadding(Ui.dp(this, 14), Ui.dp(this, 12), Ui.dp(this, 14), Ui.dp(this, 16));
        grade = new LinearLayout(this);
        grade.setOrientation(LinearLayout.VERTICAL);
        for (int f = 0; f < 2; f++) {
            LinearLayout fila = new LinearLayout(this);
            for (int k = f * 2; k < f * 2 + 2; k++) {
                LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, Ui.dp(this, 54), 1);
                if (k % 2 == 1) p.leftMargin = Ui.dp(this, 8);
                fila.addView(categorias[k] = categoria(k), p);
            }
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
            if (f == 1) p.topMargin = Ui.dp(this, 8);
            grade.addView(fila, p);
        }
        disparo = new Disparo();
        disparo.setContentDescription("Fotografar");
        disparo.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { fotografar(); } });
        raiz.addView(base);
        arrumarLado();
        setContentView(raiz);
        tela.setSurfaceTextureListener(new TextureView.SurfaceTextureListener() {
            public void onSurfaceTextureAvailable(SurfaceTexture s, int w, int h) { abrir(); }
            public void onSurfaceTextureSizeChanged(SurfaceTexture s, int w, int h) { }
            public boolean onSurfaceTextureDestroyed(SurfaceTexture s) { return true; }
            public void onSurfaceTextureUpdated(SurfaceTexture s) { }
        });
    }

    private LinearLayout categoria(final int k) {
        LinearLayout b = new LinearLayout(this);
        b.setGravity(Gravity.CENTER_VERTICAL);
        b.setPadding(Ui.dp(this, 10), 0, Ui.dp(this, 2), 0);
        ImageView i = new ImageView(this);
        i.setImageResource(ICONES[k]);
        b.addView(i, new LinearLayout.LayoutParams(Ui.dp(this, 26), Ui.dp(this, 26)));
        TextView t = Ui.texto(this, UM[k], 16, Ui.CLARO);
        t.setSingleLine();
        t.setPadding(Ui.dp(this, 7), 0, 0, 0);
        b.addView(t);
        b.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { trocar(k); } });
        return b;
    }

    /** Botão de foto do lado que a pessoa escolheu; o resto se espelha. */
    private void arrumarLado() {
        boolean e = banco.pref.getBoolean("esquerda", false);
        int foto = Ui.dp(this, 88), longe = Ui.dp(this, getResources().getConfiguration().screenWidthDp < 350 ? 18 : 28);
        LinearLayout.LayoutParams g = new LinearLayout.LayoutParams(0, -2, 1), d = new LinearLayout.LayoutParams(foto, foto);
        if (e) d.rightMargin = longe; else d.leftMargin = longe;
        base.removeAllViews();
        base.addView(e ? disparo : grade, e ? d : g);
        base.addView(e ? grade : disparo, e ? g : d);
        linha.removeAllViews();
        LinearLayout.LayoutParams u = new LinearLayout.LayoutParams(Ui.dp(this, 56), Ui.dp(this, 56)), x = new LinearLayout.LayoutParams(0, -2, 1);
        if (!e) { linha.addView(ultima, u); linha.addView(textos, x); }
        linha.addView(proximo);
        linha.addView(cancelar);
        if (e) { linha.addView(textos, x); linha.addView(ultima, u); }
        agora.setGravity(e ? Gravity.END : Gravity.START);
        sub.setGravity(e ? Gravity.END : Gravity.START);
    }

    private void ajustes() {
        new AlertDialog.Builder(this).setTitle("Botão de foto")
                .setSingleChoiceItems(new String[]{"À direita", "À esquerda"}, banco.pref.getBoolean("esquerda", false) ? 1 : 0, new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        banco.pref.edit().putBoolean("esquerda", w == 1).apply();
                        arrumarLado();
                        d.dismiss();
                    }
                }).setNegativeButton("Fechar", null).show();
    }

    // ------------ categorias e itens ------------
    /** O item que recebe a próxima foto. */
    private int itemAtual(String hoje) { return aberto(hoje) ? item : banco.proximo(hoje, cat); }

    private boolean aberto(String hoje) { return cat != Banco.LIVRO && item > 0 && hoje.equals(diaItem); }

    private String fotos(int n) { return n + (n == 1 ? " foto" : " fotos"); }

    private void trocar(final int k) {
        if (k == cat || ocupado || refazer > 0) return;
        String hoje = Banco.hoje();
        int n = aberto(hoje) ? banco.fotosDoItem(hoje, cat, item) : 0;
        AlertDialog.Builder b = new AlertDialog.Builder(this).setTitle("Você irá fotografar " + VARIOS[k] + "?")
                .setPositiveButton("Sim", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        if (ocupado) return;
                        cat = k;
                        item = 0;
                        recado.setVisibility(View.GONE);
                        atualizar();
                    }
                }).setNegativeButton("Cancelar", null);
        if (n > 0) b.setMessage("O " + Banco.nome(Banco.codigo(cat, item, 0)) + " fica terminado com " + fotos(n) + ".");
        b.show();
    }

    private void proximoItem() {
        String hoje = Banco.hoje();
        if (ocupado || !aberto(hoje)) return;
        final int antes = item;
        final String dia = diaItem;
        String nome = Banco.nome(Banco.codigo(cat, item, 0));
        int n = banco.fotosDoItem(hoje, cat, item);
        item = 0;
        atualizar();
        ((TextView) recado.getChildAt(0)).setText(nome + " terminado com " + fotos(n) + ". Agora é o " + Banco.nome(Banco.codigo(cat, itemAtual(hoje), 0)) + ".");
        recado.getChildAt(1).setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                recado.setVisibility(View.GONE);
                if (ocupado || item > 0) return;
                item = antes;
                diaItem = dia;
                atualizar();
            }
        });
        recado.setVisibility(View.VISIBLE);
        ui.removeCallbacks(some);
        ui.postDelayed(some, 8000);
    }

    private final Runnable some = new Runnable() { public void run() { recado.setVisibility(View.GONE); } };

    private void atualizar() {
        if (numero == null) return;
        String hoje = Banco.hoje();
        boolean refaz = refazer > 0, varias = cat != Banco.LIVRO;
        int it = itemAtual(hoje), letra = varias ? aberto(hoje) ? banco.proximaLetra(hoje, cat, it) : 1 : 0, n1 = banco.itens(hoje, cat);
        numero.setText(Banco.nome(refaz ? refazer : Banco.codigo(cat, it, Math.min(letra, Banco.LETRAS))));
        numero.setTextColor(refaz ? Ui.AMARELO : Color.WHITE);
        String[] costume = COSTUME[cat];
        agora.setText(refaz ? "Refazendo esta foto" : !varias ? "Uma foto por livro" : letra <= costume.length ? "Agora: " + costume[letra - 1] : "Foto extra");
        sub.setText("Hoje: " + n1 + " " + (n1 == 1 ? varias ? UM[cat] : "livro" : VARIOS[cat]));
        cancelar.setVisibility(refaz ? View.VISIBLE : View.GONE);
        proximo.setVisibility(varias && !refaz ? View.VISIBLE : View.GONE);
        proximo.setEnabled(aberto(hoje));
        proximo.setAlpha(aberto(hoje) ? 1 : .45f);
        boolean cheio = varias && letra > costume.length;
        if (proximo.getTag() == null || cheio != (Boolean) proximo.getTag()) { proximo.setTag(cheio); proximo.setBackground(Ui.fundo(this, cheio ? Ui.VERMELHO : Ui.CINZA, 10)); }
        for (int k = 0; k < categorias.length; k++) {
            boolean esta = k == cat;
            LinearLayout b = categorias[k];
            b.setAlpha(refaz && !esta ? .35f : 1);
            if (b.getTag() != null && esta == (Boolean) b.getTag()) continue;
            b.setTag(esta);
            b.setSelected(esta);
            b.setContentDescription(UM[k] + (esta ? ", escolhido" : ""));
            b.setBackground(Ui.fundo(this, esta ? Color.WHITE : Ui.CINZA, 10));
            ((ImageView) b.getChildAt(0)).setColorFilter(esta ? Color.BLACK : Ui.CLARO);
            TextView t = (TextView) b.getChildAt(1);
            t.setTextColor(esta ? Color.BLACK : Ui.CLARO);
            t.setTypeface(esta ? android.graphics.Typeface.DEFAULT_BOLD : android.graphics.Typeface.DEFAULT);
        }
        boolean n = Envio.situacao == Envio.LIGADO && banco.esperando() == 0 && temNova();
        situacao.setText(n ? "Atualizar o app" : Ui.situacao(this));
        situacao.setTextColor(n ? Ui.AMARELO : Ui.cor(this));
    }

    private boolean temNova() {
        try { return banco.pref.getInt("apk", 0) > getPackageManager().getPackageInfo(getPackageName(), 0).versionCode; }
        catch (PackageManager.NameNotFoundException e) { return false; }
    }

    /** O PC já baixou a versão nova: o navegador traz o arquivo e o Android pede a confirmação. */
    private void nova() {
        if (banco.esperando() > 0) { enviar(); opcoes(); return; }
        new AlertDialog.Builder(this).setTitle("Há uma versão nova do app")
                .setMessage("O navegador vai baixar o arquivo do seu PC. Abra o arquivo e toque em Atualizar.\n\nNão precisa desinstalar. As fotos e a ligação com o PC continuam.")
                .setPositiveButton("Baixar", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("http://" + banco.pref.getString("endereco", "") + ":" + Rede.PORTA + "/app/camera-do-sebo.apk"))); }
                        catch (Exception e) { Ui.aviso(Camera.this, "Não achei um navegador para baixar."); }
                    }
                }).setNegativeButton("Depois", null).show();
    }

    private void opcoes() {
        final int n = banco.esperando();
        new AlertDialog.Builder(this).setTitle("PC: " + banco.pref.getString("nome", ""))
                .setMessage(Ui.situacao(this) + ".\n\nAs fotos vão sozinhas quando o PC está ligado e o celular está no mesmo Wi-Fi. Com este app aberto, vão na hora."
                        + (n > 0 ? "\n\nNão desinstale o app enquanto houver fotos esperando." : ""))
                .setPositiveButton("Enviar agora", new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) { enviar(); } })
                .setNegativeButton("Fechar", null)
                .setNeutralButton("Trocar de PC", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) { Ui.ligar(Camera.this, new Runnable() { public void run() { enviar(); } }); }
                }).show();
    }

    // ------------ vida da tela ------------
    @Override protected void onResume() {
        super.onResume();
        visivel = true;
        ocupado = false;
        fio = new HandlerThread("camera");
        fio.start();
        cam = new Handler(fio.getLooper());
        if (giro.canDetectOrientation()) giro.enable();
        tentativas = 0;
        if (tela.isAvailable()) abrir();
        mostrarUltima();
        atualizar();
        ui.post(relogio);
    }

    @Override protected void onPause() {
        visivel = false;
        ui.removeCallbacks(relogio);
        giro.disable();
        // saiu do app logo depois do clique: espera a foto ser gravada antes de fechar a câmera
        if (ocupado && salvando != null) try { salvando.await(2500, java.util.concurrent.TimeUnit.MILLISECONDS); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        fechar();
        fio.quitSafely();
        if (!banco.pendentes().isEmpty()) Envio.agendar(this, true);
        super.onPause();
    }

    /** Enquanto o app está aberto: atualiza os números e tenta enviar a cada poucos segundos. */
    private final Runnable relogio = new Runnable() {
        int volta = 0;
        long visto = -1;
        public void run() {
            if (Envio.mudou != visto) { visto = Envio.mudou; mostrarUltima(); }
            atualizar();
            if (volta++ % 4 == 0) enviar();
            ui.postDelayed(this, 1500);
        }
    };

    private void enviar() {
        if (enviando) return;
        enviando = true;
        new Thread(new Runnable() {
            public void run() {
                try { Envio.rodar(getApplicationContext(), true); } finally { enviando = false; }
            }
        }).start();
    }

    private void mostrarUltima() {
        new Thread(new Runnable() {
            public void run() {
                java.util.List<Banco.Foto> l = banco.doDia(Banco.hoje());
                Bitmap b = null;
                if (!l.isEmpty()) {
                    Banco.Foto f = l.get(0);
                    b = Ui.mini(banco.mini(f).exists() ? banco.mini(f) : banco.arquivo(f), 200);
                }
                final Bitmap m = b;
                ui.post(new Runnable() { public void run() { ultima.setImageBitmap(m); } });
            }
        }).start();
    }

    // ------------ câmera ------------
    private void abrir() {
        if (!visivel || abrindo || aparelho != null || !tela.isAvailable()) return;
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            if (!pediuPermissao) { pediuPermissao = true; requestPermissions(new String[]{Manifest.permission.CAMERA}, 1); }
            return;
        }
        CameraManager m = (CameraManager) getSystemService(CAMERA_SERVICE);
        try {
            String id = null;
            for (String i : m.getCameraIdList()) {
                Integer lado = m.getCameraCharacteristics(i).get(CameraCharacteristics.LENS_FACING);
                if (lado != null && lado == CameraCharacteristics.LENS_FACING_BACK) { id = i; break; }
            }
            if (id == null) { Ui.aviso(this, "Não achei a câmera traseira."); return; }
            dados = m.getCameraCharacteristics(id);
            StreamConfigurationMap k = dados.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
            Size foto = escolher(k.getOutputSizes(ImageFormat.JPEG), menor < 2 ? 13500000 : 8500000);
            tamPrevia = escolher(k.getOutputSizes(SurfaceTexture.class), menor == 0 ? 1440 * 1080 : menor == 1 ? 1024 * 768 : 640 * 480);
            leitor = ImageReader.newInstance(foto.getWidth(), foto.getHeight(), ImageFormat.JPEG, 2);
            leitor.setOnImageAvailableListener(chegou, cam);
            abrindo = true;
            m.openCamera(id, new CameraDevice.StateCallback() {
                @Override public void onOpened(CameraDevice d) {
                    abrindo = false;
                    if (!visivel) { d.close(); return; }
                    aparelho = d;
                    iniciar();
                }
                @Override public void onDisconnected(CameraDevice d) { abrindo = false; d.close(); aparelho = null; sessao = null; deNovo(); }
                @Override public void onError(CameraDevice d, int e) { abrindo = false; d.close(); aparelho = null; sessao = null; deNovo(); }
            }, cam);
        } catch (Exception e) {
            abrindo = false;
            deNovo();
        }
    }

    private void deNovo() {
        ui.post(new Runnable() {
            public void run() {
                ocupado = false;
                if (!visivel) return;
                if (tentativas++ < 4) ui.postDelayed(new Runnable() { public void run() { abrir(); } }, 700);
                else Ui.aviso(Camera.this, "A câmera não abriu. Feche outros apps que usam a câmera e abra este de novo.");
            }
        });
    }

    /** O maior tamanho 4:3 até o limite; se não houver 4:3, o maior até o limite. */
    static Size escolher(Size[] l, long max) {
        Size b = null, q = null, menor = l[0];
        for (Size s : l) {
            long a = (long) s.getWidth() * s.getHeight();
            if (a < (long) menor.getWidth() * menor.getHeight()) menor = s;
            if (a > max) continue;
            if (q == null || a > (long) q.getWidth() * q.getHeight()) q = s;
            boolean quatroTres = Math.abs(s.getWidth() * 3 - s.getHeight() * 4) <= s.getHeight() * 4 / 50;
            if (quatroTres && (b == null || a > (long) b.getWidth() * b.getHeight())) b = s;
        }
        return b != null ? b : q != null ? q : menor;
    }

    private void iniciar() {
        try {
            SurfaceTexture s = tela.getSurfaceTexture();
            if (s == null) return;
            s.setDefaultBufferSize(tamPrevia.getWidth(), tamPrevia.getHeight());
            superficie = new Surface(s);
            previa = aparelho.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);
            previa.addTarget(superficie);
            aparelho.createCaptureSession(Arrays.asList(superficie, leitor.getSurface()), new CameraCaptureSession.StateCallback() {
                @Override public void onConfigured(CameraCaptureSession c) { if (aparelho == null) return; sessao = c; tentativas = 0; repetir(); }
                @Override public void onConfigureFailed(CameraCaptureSession c) { menor++; fechar(); deNovo(); }
            }, cam);
        } catch (Exception e) { fechar(); deNovo(); }
    }

    private boolean tem(CameraCharacteristics.Key<int[]> k, int v) {
        int[] l = dados.get(k);
        if (l != null) for (int i : l) if (i == v) return true;
        return false;
    }

    private boolean focoAutomatico() {
        Float perto = dados.get(CameraCharacteristics.LENS_INFO_MINIMUM_FOCUS_DISTANCE);
        return perto != null && perto > 0 && tem(CameraCharacteristics.CONTROL_AF_AVAILABLE_MODES, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE);
    }

    private Rect recorte() {
        Rect r = dados.get(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE);
        return new Rect(0, 0, r.width(), r.height());
    }

    private void ajustar(CaptureRequest.Builder q) {
        q.set(CaptureRequest.CONTROL_MODE, CaptureRequest.CONTROL_MODE_AUTO);
        q.set(CaptureRequest.CONTROL_AE_MODE, CaptureRequest.CONTROL_AE_MODE_ON);     // sem flash: reflete na capa
        q.set(CaptureRequest.CONTROL_AWB_MODE, CaptureRequest.CONTROL_AWB_MODE_AUTO);
        if (focoAutomatico()) q.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE);
        Rect r = recorte();
        q.set(CaptureRequest.SCALER_CROP_REGION, r);
        Integer regioes = dados.get(CameraCharacteristics.CONTROL_MAX_REGIONS_AF);
        if (regioes != null && regioes > 0) {
            MeteringRectangle m = foco != null ? foco : new MeteringRectangle(r.left + r.width() * 3 / 10, r.top + r.height() * 3 / 10, r.width() * 4 / 10, r.height() * 4 / 10, 800);
            q.set(CaptureRequest.CONTROL_AF_REGIONS, new MeteringRectangle[]{m});
        }
        // mesa branca engana o medidor e escurece a foto: compensa um pouco
        Range<Integer> faixa = dados.get(CameraCharacteristics.CONTROL_AE_COMPENSATION_RANGE);
        android.util.Rational passo = dados.get(CameraCharacteristics.CONTROL_AE_COMPENSATION_STEP);
        if (faixa != null && passo != null && passo.floatValue() > 0)
            q.set(CaptureRequest.CONTROL_AE_EXPOSURE_COMPENSATION, faixa.clamp(Math.round(.5f / passo.floatValue())));
    }

    private void repetir() {
        if (sessao == null || previa == null) return;
        try {
            ajustar(previa);
            sessao.setRepeatingRequest(previa.build(), null, cam);
        } catch (Exception e) { /* a câmera fechou no meio; deNovo() cuida */ }
    }

    private void focar(float x, float y) {
        if (dados == null || sessao == null || ocupado) return;
        Rect r = recorte();
        // a tela em pé corresponde ao sensor girado
        Integer s = dados.get(CameraCharacteristics.SENSOR_ORIENTATION);
        float sx = s != null && s == 270 ? 1 - y : y, sy = s != null && s == 270 ? x : 1 - x;
        int l = r.width() / 7;
        int px = Math.max(r.left, Math.min(r.right - l, r.left + Math.round(sx * r.width()) - l / 2));
        int py = Math.max(r.top, Math.min(r.bottom - l, r.top + Math.round(sy * r.height()) - l / 2));
        foco = new MeteringRectangle(px, py, l, l, 1000);
        moldura.tocar(x, y);
        repetir();
    }

    @Override public boolean onKeyDown(int k, KeyEvent e) {
        // botão de volume ou controle remoto bluetooth também fotografa
        if (k == KeyEvent.KEYCODE_VOLUME_UP || k == KeyEvent.KEYCODE_VOLUME_DOWN || k == KeyEvent.KEYCODE_CAMERA) {
            if (e.getRepeatCount() == 0) fotografar();
            return true;
        }
        return super.onKeyDown(k, e);
    }

    @Override public boolean onKeyUp(int k, KeyEvent e) {
        return k == KeyEvent.KEYCODE_VOLUME_UP || k == KeyEvent.KEYCODE_VOLUME_DOWN || super.onKeyUp(k, e);
    }

    private void fotografar() {
        if (ocupado || sessao == null) return;
        if (getFilesDir().getUsableSpace() < 150L * 1024 * 1024) {
            Ui.aviso(this, "O celular está sem espaço. Ligue o PC para enviar as fotos ou libere memória.");
            return;
        }
        String hoje = Banco.hoje();
        if (refazer == 0 && aberto(hoje) && banco.proximaLetra(hoje, cat, item) > Banco.LETRAS) {
            Ui.aviso(this, "Este item já tem " + Banco.LETRAS + " fotos. Toque em Próximo item.");
            return;
        }
        recado.setVisibility(View.GONE);
        ocupado = true;
        salvando = new java.util.concurrent.CountDownLatch(1);
        quando = new Date();
        alvo = refazer;
        alvoDia = diaRefazer;
        alvoCat = cat;
        alvoItem = item;
        alvoDiaItem = diaItem;
        disparo.setAlpha(.35f);
        final int id = ++pedido;
        // se nada chegar em 9 s, destrava e avisa
        ui.postDelayed(new Runnable() { public void run() { if (ocupado && pedido == id) falhou(); } }, 9000);
        cam.post(new Runnable() { public void run() { if (focoAutomatico()) prenderFoco(id); else capturar(id, false); } });
    }

    private volatile int pedido;
    private volatile java.util.concurrent.CountDownLatch salvando;

    /** Trava o foco antes de disparar, com limite de 1,9 s para nunca prender o usuário. */
    private void prenderFoco(final int id) {
        final boolean[] foi = new boolean[1], insistiu = new boolean[1];
        final Runnable vai = new Runnable() { public void run() { if (!foi[0]) { foi[0] = true; capturar(id, insistiu[0]); } } };
        try {
            CaptureRequest.Builder q = aparelho.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);
            q.addTarget(superficie);
            ajustar(q);
            CameraCaptureSession.CaptureCallback olha = new CameraCaptureSession.CaptureCallback() {
                @Override public void onCaptureCompleted(CameraCaptureSession s, CaptureRequest r, TotalCaptureResult t) {
                    Integer e = t.get(CaptureResult.CONTROL_AF_STATE);
                    if (e == null || foi[0]) return;
                    if (e == CaptureResult.CONTROL_AF_STATE_FOCUSED_LOCKED) vai.run();
                    else if (e == CaptureResult.CONTROL_AF_STATE_NOT_FOCUSED_LOCKED && !insistiu[0]) {
                        insistiu[0] = true;             // não focou: procura o foco do zero, uma vez
                        try {
                            CaptureRequest.Builder n = aparelho.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);
                            n.addTarget(superficie);
                            ajustar(n);
                            n.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_AUTO);
                            s.setRepeatingRequest(n.build(), this, cam);
                            n.set(CaptureRequest.CONTROL_AF_TRIGGER, CaptureRequest.CONTROL_AF_TRIGGER_START);
                            s.capture(n.build(), this, cam);
                        } catch (Exception x) { vai.run(); }
                    }
                }
            };
            q.set(CaptureRequest.CONTROL_AF_TRIGGER, CaptureRequest.CONTROL_AF_TRIGGER_START);
            sessao.capture(q.build(), olha, cam);
            q.set(CaptureRequest.CONTROL_AF_TRIGGER, CaptureRequest.CONTROL_AF_TRIGGER_IDLE);
            sessao.setRepeatingRequest(q.build(), olha, cam);
            cam.postDelayed(vai, 1900);
        } catch (Exception e) { vai.run(); }
    }

    private void capturar(int id, boolean focoFixo) {
        if (id != pedido) return;
        try {
            CaptureRequest.Builder q = aparelho.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE);
            q.addTarget(leitor.getSurface());
            ajustar(q);
            if (focoFixo) q.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_AUTO);   // mantém o foco recém-travado
            q.set(CaptureRequest.JPEG_QUALITY, (byte) 95);
            Integer s = dados.get(CameraCharacteristics.SENSOR_ORIENTATION);
            q.set(CaptureRequest.JPEG_ORIENTATION, s == null ? 90 : s);    // tela sempre em pé
            sessao.capture(q.build(), new CameraCaptureSession.CaptureCallback() {
                @Override public void onCaptureFailed(CameraCaptureSession c, CaptureRequest r, CaptureFailure f) { ui.post(new Runnable() { public void run() { falhou(); } }); }
            }, cam);
        } catch (Exception e) { ui.post(new Runnable() { public void run() { falhou(); } }); }
    }

    private void falhou() {
        if (!ocupado) return;
        pedido++;
        ocupado = false;
        disparo.setAlpha(1);
        vibrar(new long[]{0, 120, 90, 120, 90, 120});
        Ui.aviso(this, "Esta foto não saiu. Tire de novo.");
        soltar();
    }

    private void soltar() {
        if (sessao == null) return;
        try {
            if (focoAutomatico()) {
                ajustar(previa);
                previa.set(CaptureRequest.CONTROL_AF_TRIGGER, CaptureRequest.CONTROL_AF_TRIGGER_CANCEL);
                sessao.capture(previa.build(), null, cam);
                previa.set(CaptureRequest.CONTROL_AF_TRIGGER, CaptureRequest.CONTROL_AF_TRIGGER_IDLE);
            }
        } catch (Exception e) { /* câmera fechada */ }
        repetir();
    }

    @SuppressWarnings("deprecation")
    private void vibrar(long[] p) {
        Vibrator v = (Vibrator) getSystemService(VIBRATOR_SERVICE);
        if (v != null && v.hasVibrator()) v.vibrate(p, -1);
    }

    private final ImageReader.OnImageAvailableListener chegou = new ImageReader.OnImageAvailableListener() {
        public void onImageAvailable(ImageReader l) {
            byte[] d;
            Image i = null;
            try {
                i = l.acquireNextImage();
                if (i == null) return;
                ByteBuffer b = i.getPlanes()[0].getBuffer();
                d = new byte[b.remaining()];
                b.get(d);
            } catch (Exception e) { d = null; } finally { if (i != null) i.close(); }
            if (!ocupado) return;                  // chegou depois do limite: já foi avisado como falha
            final byte[] jpeg = d;
            Banco.Foto f = null;
            String erro = null;
            try {
                if (jpeg == null || jpeg.length < 10000) throw new java.io.IOException("vazia");
                f = banco.guardar(jpeg, quando, alvo, alvoDia, alvoCat, alvoItem, alvoDiaItem);
            } catch (Exception e) { erro = "" + e.getMessage(); }
            java.util.concurrent.CountDownLatch t = salvando;
            if (t != null) t.countDown();
            final boolean ok = f != null;
            final Banco.Foto nova = f;
            final Bitmap m = ok ? Ui.mini(banco.arquivo(f), 200) : null;
            ui.post(new Runnable() {
                public void run() {
                    if (!ok) { falhou(); return; }
                    pedido++;
                    ocupado = false;
                    if (alvo == 0) { item = Banco.item(nova.num); diaItem = nova.dia; }
                    refazer = 0;
                    disparo.setAlpha(1);
                    vibrar(new long[]{0, 45});
                    moldura.piscar();
                    ultima.setImageBitmap(m);
                    atualizar();
                    soltar();
                    enviar();
                }
            });
        }
    };

    private void fechar() {
        pedido++;
        ocupado = false;
        if (disparo != null) ui.post(new Runnable() { public void run() { disparo.setAlpha(1); } });
        try { if (sessao != null) sessao.close(); } catch (Exception e) { /* já fechada */ }
        sessao = null;
        if (aparelho != null) aparelho.close();
        aparelho = null;
        if (leitor != null) leitor.close();
        leitor = null;
        if (superficie != null) superficie.release();
        superficie = null;
        foco = null;
    }

    @Override public void onRequestPermissionsResult(int c, String[] p, int[] r) {
        if (r.length > 0 && r[0] == PackageManager.PERMISSION_GRANTED) { abrir(); return; }
        if (r.length == 0) { pediuPermissao = false; return; }
        new AlertDialog.Builder(this).setTitle("Preciso da câmera").setMessage("Sem essa permissão o app não consegue fotografar.")
                .setPositiveButton("Permitir", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        if (shouldShowRequestPermissionRationale(Manifest.permission.CAMERA)) requestPermissions(new String[]{Manifest.permission.CAMERA}, 1);
                        else startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())));
                    }
                }).setNegativeButton("Agora não", null).show();
    }

    // ------------ desenhos ------------
    private class Moldura extends View {
        final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        float tx = -1, ty;
        long ate, flash;

        Moldura() { super(Camera.this); }

        void tocar(float x, float y) { tx = x; ty = y; ate = System.currentTimeMillis() + 900; invalidate(); }
        void piscar() { flash = System.currentTimeMillis() + 130; invalidate(); }

        @Override protected void onDraw(Canvas c) {
            int w = getWidth(), h = getHeight(), topo = (h - w) / 2;
            float m = w * .03f;
            // cantos do quadrado: o livro deve ficar dentro, com um pouco de fundo branco em volta
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeWidth(Ui.dp(Camera.this, 3));
            p.setColor(0xE6FFFFFF);
            float x0 = m, x1 = w - m, y0 = h * .04f, y1 = h * .96f, t = w * .1f;
            float[][] k = {{x0, y0, 1, 1}, {x1, y0, -1, 1}, {x0, y1, 1, -1}, {x1, y1, -1, -1}};
            for (float[] q : k) {
                c.drawLine(q[0], q[1], q[0] + q[2] * t, q[1], p);
                c.drawLine(q[0], q[1], q[0], q[1] + q[3] * t, p);
            }
            long agora = System.currentTimeMillis();
            if (agora < ate) {
                p.setColor(Ui.AMARELO);
                c.drawCircle(tx * w, ty * h, w * .08f, p);
                postInvalidateDelayed(ate - agora + 5);
            }
            if (agora < flash) { c.drawColor(0xCCFFFFFF); postInvalidateDelayed(flash - agora + 5); }
        }
    }

    private class Disparo extends View {
        final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        Disparo() { super(Camera.this); setClickable(true); }
        @Override protected void onDraw(Canvas c) {
            float r = getWidth() / 2f;
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeWidth(r * .1f);
            p.setColor(Color.WHITE);
            c.drawCircle(r, r, r * .93f, p);
            p.setStyle(Paint.Style.FILL);
            p.setColor(isPressed() ? Ui.VERMELHO : Color.WHITE);
            c.drawCircle(r, r, r * .77f, p);
        }
        @Override protected void drawableStateChanged() { super.drawableStateChanged(); invalidate(); }
    }
}
