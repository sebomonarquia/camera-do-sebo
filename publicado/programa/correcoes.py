"""Liga o "Corrigir recorte" do painel ao acervo: abre a foto, guarda a correção em andamento e grava a escolhida."""
import io
import secrets
import threading

import cv2
import numpy as np

import corrigir
import tratamento
from acervo import partes

SOLTAR = 600        # segundos sem uso até liberar a memória da correção


class Fechada(Exception):
    pass


def girar(dados, giro):
    """A foto original com o giro pedido no painel."""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(dados))).convert("RGB").rotate(-giro, expand=True)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=95, subsampling=0)
    return b.getvalue()


def margem(num):
    """Capa e verso de CD e LP vão até a beirada da foto; o resto tem o respiro branco dos livros."""
    cat, _, letra = partes(num)
    return 0 if cat in ("CD", "LP") and letra <= 2 else tratamento.MARGEM


def png(m):
    return cv2.imencode(".png", m)[1].tobytes()


def contorno(ac, f, forma):
    """O contorno guardado desta foto, já no giro certo; None se não houver ou não servir."""
    r = ac.ler_recorte(f)
    if not r:
        return None
    m = cv2.imdecode(np.frombuffer(r[0], np.uint8), cv2.IMREAD_GRAYSCALE)
    if m is None:
        return None
    if r[1]:
        m = np.ascontiguousarray(np.rot90(m, -r[1] // 90))
    return m if m.shape == tuple(forma[:2]) else None


class Oficina:
    """Uma correção por vez, que é como o painel trabalha."""
    Fechada = Fechada

    def __init__(self, ac, pasta):
        self.ac, self.pasta = ac, pasta
        self.tr, self.usando = None, threading.Lock()     # usando: as redes do recorte, divididas com a fila
        self.trava, self.sam, self.c, self.id, self.rel = threading.RLock(), None, None, "", None

    def _adiar(self):
        if self.rel:
            self.rel.cancel()
        self.rel = threading.Timer(SOLTAR, self._soltar)
        self.rel.daemon = True
        self.rel.start()

    def _soltar(self):
        with self.trava:
            self.c = self.sam = None
            self.id = ""

    def abrir(self, f):
        with open(self.ac.original(f), "rb") as arq:
            dados = arq.read()
        a = tratamento.abrir(girar(dados, f["giro"]) if f["giro"] else dados)
        with self.trava:
            tr = self.tr[partes(f["num"])[0]]
            m = contorno(self.ac, f, a.shape)
            refeito = m is None
            if refeito:                                  # foto recortada por versão antiga: recorta com a de agora
                try:
                    with self.usando:
                        m, _ = tr.mascara(a)
                except tratamento.FotoInvalida:
                    m = np.zeros(a.shape[:2], np.uint8)
            if self.sam is None:
                self.sam = corrigir.Sam(self.pasta)
            self.c = corrigir.Correcao(a, m, tr, self.sam)
            self.f, self.n, self.pronta, self.id = dict(f), 0, None, secrets.token_hex(8)
            # quem já corrigiu à mão está voltando para acertar mais um detalhe: não mexe sozinho
            estado, texto = ("nada", "Esta foto já foi corrigida por você. Clique no que ainda falta acertar.") if f["modo"] == "corrigida" else self.c.verificar()
            if refeito and estado == "nada":
                texto = "Recortei a foto de novo. Se ficou certa, clique em Usar esta. Se não, clique no pedaço que faltou ou que sobrou."
            self._adiar()
            return {**self.situacao(), "achou": estado, "texto": texto}

    def _aberta(self, i):
        if not self.c or i != self.id:
            raise Fechada("Esta correção foi fechada. Abra a foto e clique em Corrigir recorte de novo.")
        self._adiar()
        return self.c

    def situacao(self):
        c = self.c
        return {"id": self.id, "n": self.n, "volta": bool(c.volta), "opcoes": len(c.opcoes), "qual": c.qual, "vazio": not c.k.any()}

    def fazer(self, i, o, q, corpo):
        with self.trava:
            c = self._aberta(i)
            v = lambda k: float(q[k])
            if o == "clicar":
                ok = c.clicar(v("x"), v("y"), q["mais"] == "1")
            elif o == "cercar":
                ok = c.cercar(v("x0"), v("y0"), v("x1"), v("y1"))
            elif o == "pincel":
                p = np.array([float(z) for z in corpo.decode("ascii").split(",")])
                if not 2 <= len(p) <= 8000 or len(p) % 2 or not np.isfinite(p).all():
                    raise ValueError("traço")
                ok = c.pincel(p, v("raio"), q["mais"] == "1") or True
            elif o == "outra":
                ok = c.outra()
            elif o == "desfazer":
                ok = c.desfazer() or True
            elif o == "limpar":
                ok = c.limpar() or True
            else:
                raise ValueError("o")
            if ok:
                self.n += 1
                self.pronta = None
            return {**self.situacao(), "ok": bool(ok)}

    def foto(self, i):
        with self.trava:
            return cv2.imencode(".jpg", self._aberta(i).b, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()

    def veu(self, i):
        """O que fica de fora aparece escurecido, com uma linha no contorno."""
        with self.trava:
            k = self._aberta(i).k
        z = np.zeros((*k.shape, 4), np.uint8)
        z[k == 0] = (45, 20, 35, 165)
        cv2.drawContours(z, cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], -1, (60, 60, 255, 255), 3)
        return png(z)

    def previa(self, i):
        with self.trava:
            c, n, num = self._aberta(i), self.n, self.f["num"]
            if self.pronta and self.pronta[0] == n:
                return self.pronta[1]
            m = c.mascara()
            tr, a = c.tr, c.a
        if (m > 127).mean() < .002:
            raise Fechada("Ainda não há nada recortado. Cerque com o mouse cada item da foto.")
        jpeg, _ = tr.terminar(a, m, tr.capa_clara(a, m), (), margem(num))
        with self.trava:
            if i == self.id and n == self.n:
                self.pronta = n, jpeg, png(m)
        return jpeg

    def usar(self, i):
        self.previa(i)
        with self.trava:
            self._aberta(i)
            if not self.pronta or not self.ac.usar_corrigida(self.f, self.pronta[2], self.pronta[1]):
                raise Fechada("A foto mudou enquanto era corrigida. Abra de novo para corrigir.")
            self.c, self.id = None, ""

    def fechar(self, i):
        with self.trava:
            if i == self.id:
                self.c, self.id = None, ""
