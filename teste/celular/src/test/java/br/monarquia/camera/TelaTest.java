package br.monarquia.camera;

import static org.junit.Assert.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Rect;
import android.hardware.camera2.*;
import android.media.Image;
import android.media.ImageReader;
import android.os.Bundle;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.*;
import java.io.File;
import java.io.FileOutputStream;
import java.lang.reflect.Field;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import org.junit.*;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.*;
import org.robolectric.shadows.ShadowDialog;

/** O app de verdade, tela por tela, com a câmera de mentira. Antes: montar o APK em /tmp/apk (a.apk e gen, passos aapt do montar.sh).
 *  Depois: mvn -q test. As imagens das telas ficam em /tmp/telas. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 34, qualifiers = "w360dp-h760dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class TelaTest {
    ActivityController<Camera> t;
    Camera a;
    byte[] jpeg;

    @Before public void abre() throws Exception {
        Field um = Banco.class.getDeclaredField("um");
        um.setAccessible(true);
        um.set(null, null);
        jpeg = Files.readAllBytes(new File("/home/claude/foto/in/001.jpg").toPath());
        abrir(null);
    }

    void abrir(Bundle b) throws Exception {
        t = Robolectric.buildActivity(Camera.class);
        if (b == null) t.setup(); else t.create(b).start().restoreInstanceState(b).resume().visible();
        a = t.get();
        espera();
    }

    void espera() { Shadows.shadowOf(Looper.getMainLooper()).idle(); }
    Object campo(String n) throws Exception { Field f = Camera.class.getDeclaredField(n); f.setAccessible(true); return f.get(a); }
    void por(String n, Object v) throws Exception { Field f = Camera.class.getDeclaredField(n); f.setAccessible(true); f.set(a, v); }
    String txt(String n) throws Exception { return ((TextView) campo(n)).getText().toString(); }

    /** Clique de verdade no botão, com a resposta da câmera imitada. */
    void foto() throws Exception {
        CameraCharacteristics d = mock(CameraCharacteristics.class);
        when(d.get(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE)).thenReturn(new Rect(0, 0, 4000, 3000));
        CameraDevice ap = mock(CameraDevice.class);
        when(ap.createCaptureRequest(anyInt())).thenAnswer(i -> mock(CaptureRequest.Builder.class));
        por("dados", d);
        por("aparelho", ap);
        por("sessao", mock(CameraCaptureSession.class));
        por("leitor", mock(ImageReader.class));
        ((View) campo("disparo")).performClick();
        if (!(Boolean) campo("ocupado")) return;       // o app recusou o clique
        Image im = mock(Image.class);
        Image.Plane p = mock(Image.Plane.class);
        when(p.getBuffer()).thenReturn(ByteBuffer.wrap(jpeg));
        when(im.getPlanes()).thenReturn(new Image.Plane[]{p});
        ImageReader r = mock(ImageReader.class);
        when(r.acquireNextImage()).thenReturn(im);
        ((ImageReader.OnImageAvailableListener) campo("chegou")).onImageAvailable(r);
        espera();
        Thread.sleep(3);
    }

    AlertDialog troca(int k) throws Exception {
        ShadowDialog.reset();
        ((View[]) campo("categorias"))[k].performClick();
        espera();
        return (AlertDialog) ShadowDialog.getLatestDialog();
    }
    void sim(int k) throws Exception { troca(k).getButton(AlertDialog.BUTTON_POSITIVE).performClick(); espera(); }

    void tela(String n) throws Exception {
        View v = a.getWindow().getDecorView();
        Bitmap b = Bitmap.createBitmap(v.getWidth(), v.getHeight(), Bitmap.Config.ARGB_8888);
        v.draw(new Canvas(b));
        new File("/tmp/telas").mkdirs();
        try (FileOutputStream o = new FileOutputStream("/tmp/telas/" + n + ".png")) { b.compress(Bitmap.CompressFormat.PNG, 90, o); }
    }

    @Test public void livro() throws Exception {
        assertEquals("L001", txt("numero"));
        assertEquals(View.GONE, ((View) campo("proximo")).getVisibility());
        tela("1-livro");
        foto();
        foto();
        assertEquals("L003", txt("numero"));
        assertEquals("Hoje: 2 livros", txt("sub"));
    }

    @Test public void cdsPorItem() throws Exception {
        foto();
        AlertDialog d = troca(Banco.CD);
        assertEquals("Você irá fotografar CDs?", ((TextView) d.findViewById(a.getResources().getIdentifier("alertTitle", "id", "android"))).getText().toString());
        d.getButton(AlertDialog.BUTTON_NEGATIVE).performClick();
        espera();
        assertEquals("cancelar não troca", "L002", txt("numero"));
        sim(Banco.CD);
        assertEquals("CD001-A", txt("numero"));
        assertEquals("Agora: capa", txt("agora"));
        assertFalse(((View) campo("proximo")).isEnabled());
        foto();
        assertEquals("CD001-B", txt("numero"));
        foto();
        tela("2-cd");
        foto();
        assertEquals("CD001-D", txt("numero"));
        assertEquals("Foto extra", txt("agora"));
        assertEquals("botão vermelho depois das fotos de costume", true, ((View) campo("proximo")).getTag());
        tela("3-cd-extra");
        ((View) campo("proximo")).performClick();
        assertEquals("CD002-A", txt("numero"));
        LinearLayout r = (LinearLayout) campo("recado");
        assertEquals("CD001 terminado com 3 fotos. Agora é o CD002.", ((TextView) r.getChildAt(0)).getText().toString());
        espera();
        tela("4-proximo");
        r.getChildAt(1).performClick();
        assertEquals("Voltar reabre o item", "CD001-D", txt("numero"));
        foto();
        ((View) campo("proximo")).performClick();
        foto();
        assertEquals("CD002-B", txt("numero"));
        assertEquals("Hoje: 2 CDs", txt("sub"));
        List<String> l = new ArrayList<>();
        for (Banco.Foto f : Banco.de(a).doDia(Banco.hoje())) l.add(f.nome());
        assertEquals("[CD002-A, CD001-D, CD001-C, CD001-B, CD001-A, L001]", l.toString());
    }

    @Test public void trocarOuFecharTerminaOItem() throws Exception {
        sim(Banco.LP);
        foto();
        AlertDialog d = troca(Banco.DVD);
        assertEquals("O LP001 fica terminado com 1 foto.", ((TextView) d.findViewById(android.R.id.message)).getText().toString());
        d.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
        espera();
        assertEquals("DVD001-A", txt("numero"));
        for (int i = 0; i < 3; i++) foto();
        assertEquals("Foto extra", txt("agora"));
        sim(Banco.LP);
        assertEquals("LP002-A", txt("numero"));
        for (String s : new String[]{"Agora: capa", "Agora: verso", "Agora: lado A", "Agora: lado B", "Foto extra"}) { assertEquals(s, txt("agora")); foto(); }
        // app em segundo plano e recriado pelo Android: continua no mesmo item
        Bundle b = new Bundle();
        t.pause().stop().saveInstanceState(b).destroy();
        abrir(b);
        assertEquals("LP002-F", txt("numero"));
        // app fechado e aberto de novo: Livro
        t.pause().stop().destroy();
        abrir(null);
        assertEquals("L001", txt("numero"));
        sim(Banco.LP);
        assertEquals("LP003-A", txt("numero"));
    }

    @Test public void refazerELetraApagada() throws Exception {
        sim(Banco.CD);
        foto();
        foto();
        Banco b = Banco.de(a);
        String hoje = Banco.hoje();
        b.apagar(b.achar(hoje, Banco.codigo(Banco.CD, 1, 2)));
        t.newIntent(new Intent(a, Camera.class).putExtra("refazer", Banco.codigo(Banco.CD, 1, 1)).putExtra("dia", hoje));
        espera();
        assertEquals("CD001-A", txt("numero"));
        assertEquals("Refazendo esta foto", txt("agora"));
        ShadowDialog.reset();
        ((View[]) campo("categorias"))[0].performClick();
        assertNull("não troca de categoria no meio do refazer", ShadowDialog.getLatestDialog());
        tela("5-refazer");
        foto();
        assertEquals(2, b.achar(hoje, Banco.codigo(Banco.CD, 1, 1)).versao);
        assertEquals("letra apagada não volta a ser usada", "CD001-C", txt("numero"));
    }

    @Test public void limiteDeLetrasEUltimoDoPc() throws Exception {
        Banco b = Banco.de(a);
        b.pref.edit().putInt(Banco.chaveUltimo(Banco.DVD, Banco.hoje()), 7).commit();
        sim(Banco.DVD);
        assertEquals("outro celular já usou até o 7", "DVD008-A", txt("numero"));
        for (int i = 0; i < 27; i++) foto();
        assertEquals(26, b.fotosDoItem(Banco.hoje(), Banco.DVD, 8));
        assertEquals("DVD008-Z", txt("numero"));
        assertEquals(false, campo("ocupado"));
    }

    @Test public void botaoAEsquerda() throws Exception {
        sim(Banco.CD);
        foto();
        Banco.de(a).pref.edit().putBoolean("esquerda", true).commit();
        t.pause().stop().destroy();
        abrir(null);
        sim(Banco.CD);
        LinearLayout base = (LinearLayout) campo("base");
        assertSame(campo("disparo"), base.getChildAt(0));
        foto();
        tela("6-esquerda");
    }

    @Test @Config(sdk = 34, qualifiers = "w320dp-h533dp-hdpi") public void telaPequena() throws Exception {
        sim(Banco.DVD);
        for (int i = 0; i < 3; i++) foto();
        tela("7-pequena");
        View b = (View) campo("base");
        assertTrue("botões cabem na tela", b.getBottom() <= ((View) b.getParent()).getHeight() && b.getHeight() >= Ui.dp(a, 116));
    }

    @Test public void fotosDoDia() throws Exception {
        foto();
        sim(Banco.CD);
        foto();
        ActivityController<Fotos> f = Robolectric.buildActivity(Fotos.class).setup();
        espera();
        f.pause();
        Camera antes = a;
        View v = f.get().getWindow().getDecorView();
        GridView g = acha(v);
        assertEquals(2, g.getAdapter().getCount());
        assertEquals("CD001-A", ((TextView) ((ViewGroup) g.getChildAt(0)).getChildAt(1)).getText().toString());
    }

    GridView acha(View v) {
        if (v instanceof GridView) return (GridView) v;
        if (v instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) v).getChildCount(); i++) { GridView g = acha(((ViewGroup) v).getChildAt(i)); if (g != null) return g; }
        return null;
    }
}
