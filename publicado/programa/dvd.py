"""Recorte de DVDs e Blu-rays: caixa fechada, caixa aberta, luvas, boxes, pilhas e digipaks compridos.

Mesmo tratamento dos livros (luz, cor, filtro e montagem), só com três redes próprias, treinadas com
DVDs e Blu-rays. Nada aqui muda o recorte dos livros.
"""
import os

import cv2
import numpy as np
import onnxruntime as ort

import disco
import duvida
import tratamento as T


def fechar_mordida(a, m):
    """Capa branca encostada em parede branca: a rede às vezes morde um pedaço da lateral.
    Só fecha mordida funda, em peça única e compacta, e só onde o fundo é claro e limpo: sombra nunca volta."""
    k = (m > 127).astype(np.uint8)
    tam = max(k.shape)
    cs = [c for c in cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0] if cv2.contourArea(c) > .01 * tam * tam]
    if len(cs) != 1:
        return m
    h = cv2.convexHull(cs[0])
    if cv2.contourArea(cs[0]) < .985 * cv2.contourArea(h):
        return m
    f = np.zeros_like(k)
    cv2.fillPoly(f, [h], 1)
    luz = cv2.cvtColor(a, cv2.COLOR_BGR2LAB)[..., 0]
    fora = luz[cv2.dilate(f, np.ones((round(tam * .02),) * 2, np.uint8)) == 0]
    if len(fora) < 1000:
        return m
    claro = np.percentile(fora[::50], 70) - 14
    n, r, st, _ = cv2.connectedComponentsWithStats(((f > 0) & (k == 0)).astype(np.uint8))
    for j in range(1, n):
        if st[j, 4] < .0005 * tam * tam:
            continue
        p = (r == j).astype(np.uint8)
        fundo = cv2.distanceTransform(cv2.copyMakeBorder(p, 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 3).max()
        if fundo > .0067 * tam and np.percentile(luz[p > 0], 10) > claro:
            m = np.maximum(m, p * 255)
    return m


def aprumar(c, tam):
    """Lado de caixa é reto (ou curva bem suave). Sombra que sobra para fora e mordida para dentro são
    aparadas até perto do lado; o recorte natural da caixa aberta, de poucos pixels, continua."""
    m = np.zeros((int(c[:, 1].max()) + 40, int(c[:, 0].max()) + 40), np.uint8)
    cv2.fillPoly(m, [np.round(c).astype(np.int32)], 1)
    h, q = cv2.convexHull(c[:, None].astype(np.float32)), None
    for e in np.arange(.015, .09, .005):
        p = cv2.approxPolyDP(h, e * cv2.arcLength(h, True), True)
        if len(p) == 4:
            q = p[:, 0]
            break
    if q is None or cv2.contourArea(c[:, None].astype(np.float32)) < .93 * cv2.contourArea(q[:, None]):
        return c
    if cv2.contourArea(q[:, None], True) < 0:
        q = q[::-1]
    lados = [np.linalg.norm(q[(i + 1) % 4] - q[i]) for i in range(4)]
    aberta = max(lados[0], lados[2]) > 1.7 * max(lados[1], lados[3]) or max(lados[1], lados[3]) > 1.7 * max(lados[0], lados[2])
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(c, -1, 0) - c, axis=1))])
    s = np.arange(0, d[-1], 1.5)
    f = np.vstack([c, c[:1]])
    pts = np.stack([np.interp(s, d, f[:, i]) for i in (0, 1)], 1)
    dentro, fora = [], []
    for i in range(4):
        a, b, L = q[i], q[(i + 1) % 4], lados[i]
        u = (b - a) / L
        n = np.array([u[1], -u[0]])
        t, y = (pts - a) @ u / L, (pts - a) @ n
        k = (t > .03) & (t < .97) & (np.abs(y) < L * .06)
        if k.sum() < 40:
            return c
        tt, yy = t[k], y[k]
        # onde está a maior parte do lado: reta que junta mais pontos; depois a curva suave
        g, melhor = np.random.default_rng(3), None
        for _ in range(160):
            j = g.integers(0, len(tt), 2)
            if abs(tt[j[0]] - tt[j[1]]) < .25:
                continue
            r = np.polyfit(tt[j], yy[j], 1)
            v = np.exp(-((yy - np.polyval(r, tt)) / (tam * .0025)) ** 2).sum()
            if melhor is None or v > melhor[0]:
                melhor = v, r
        if melhor is None:
            return c
        r = np.r_[0., melhor[1]]
        for z in (.006, .004, .0028, .0028):
            j = np.abs(yy - np.polyval(r, tt)) < tam * z
            if j.sum() < .35 * len(tt):
                return c
            r = np.polyfit(tt[j], yy[j], 2)
        if abs(r[0]) / 4 > tam * .012 or tt[j].max() - tt[j].min() < .6:
            return c
        folga = tam * (.0065 if aberta and L > 1.5 * min(lados) else .0025)
        T_ = np.linspace(-.12, 1.12, 160)
        base = a + u * (T_ * L)[:, None]
        cur = np.polyval(r, np.clip(T_, -.02, 1.02)) + np.where(T_ < -.02, (T_ + .02) * (r[1] - .04 * r[0]), np.where(T_ > 1.02, (T_ - 1.02) * (r[1] + 2.04 * r[0]), 0))
        for lista, o in ((fora, folga), (dentro, -folga)):
            borda = base + n * (cur + o)[:, None]
            longe = base + n * (cur + o + tam)[:, None]
            lista.append(np.vstack([borda, longe[::-1]]))
    H, W = m.shape
    def poli(lista):
        z = np.ones((H, W), np.uint8)
        for w in lista:
            cv2.fillPoly(z, [np.round(w).astype(np.int32)], 0)
        return z
    fo, de = poli(fora), poli(dentro)
    # canto arredondado ou com degrau é da caixa: ali só se corta o que passa, não se preenche
    for v in q:
        cv2.circle(de, tuple(int(x) for x in v), int(tam * .07), 0, -1)
    novo = (m | de) & fo
    # o que passa muito do lado não é sombra: é disco apoiado na capa, ou outra parte do objeto
    k, r, st, _ = cv2.connectedComponentsWithStats(m & (1 - novo))
    for j in range(1, k):
        x, y, w, h = st[j, :4]
        p = np.pad((r[y:y + h, x:x + w] == j).astype(np.uint8), 1)
        if 2 * cv2.distanceTransform(p, cv2.DIST_L2, 5).max() > tam * .016:
            return c
    # preencher mordida em caixa é seguro (os 4 lados são conhecidos); cortar, só pouco
    if (novo & m).sum() < .97 * m.sum() or m.sum() < .93 * novo.sum():
        return c
    p = np.pad(novo ^ m, 1)
    if 2 * cv2.distanceTransform(p, cv2.DIST_L2, 5).max() < tam * .003:    # nada que se veja: fica como está
        return c
    z = max(cv2.findContours(novo, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)[:, 0].astype(np.float32)
    w = cv2.getGaussianKernel(9, 1.6).ravel()    # tira o serrilhado do pixel inteiro
    e = np.concatenate([z[-4:], z, z[:4]])
    return np.stack([np.convolve(e[:, i], w, "valid") for i in (0, 1)], 1).astype(np.float32)


def cortar_sombra(c, tam):
    """Só a parte de aprumar que corta: preencher criava falhas novas em DVDs."""
    n = aprumar(c, tam)
    if n is c:
        return c
    H, W = (int(max(c[:, i].max(), n[:, i].max())) + 3 for i in (1, 0))
    z = []
    for p in (c, n):
        q = np.zeros((H, W), np.uint8)
        cv2.fillPoly(q, [np.round(p * 16).astype(np.int32)], 1, 8, 4)
        z.append(q)
    return max(cv2.findContours(z[0] & z[1], cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)[:, 0].astype(np.float32)


LIM = 15          # pontos de beirada mexidos na janela para valer a pena refazer


def segunda_volta(rede, b, p, g):
    """O mesmo passo2 a partir de p, mas só nas janelas em que a primeira volta mexeu na beirada (g -> p).
    Onde ela não mexeu, a resposta seria a mesma: fica p."""
    H, W = b.shape[:2]
    m, P = T.partes(p), T.P
    mexeu = cv2.integral(cv2.erode(m ^ T.partes(g), np.ones((3, 3), np.uint8)))
    B = P // 2
    bb = cv2.copyMakeBorder(b, B, B, B, B, cv2.BORDER_REPLICATE)
    gg = cv2.copyMakeBorder(p, B, B, B, B, cv2.BORDER_REPLICATE)
    centros = []
    for c in cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        c = c[:, 0].astype(np.float32)
        if len(c) < 60:
            continue
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(c, -1, 0) - c, axis=1))])
        n = max(4, int(np.ceil(s[-1] / 88)))
        i = np.searchsorted(s, np.arange(n) * s[-1] / n).clip(0, len(c) - 1)
        centros += [tuple(int(v) for v in q) for q in c[i]]
    def vale(x, y):
        x0, x1, y0, y1 = max(0, x - B), min(W, x + B), max(0, y - B), min(H, y + B)
        return mexeu[y1, x1] - mexeu[y0, x1] - mexeu[y1, x0] + mexeu[y0, x0] > LIM
    centros = [c for c in centros if vale(*c)]
    if not centros:
        return p
    w1 = np.clip(1 - np.abs(np.arange(P) - (P - 1) / 2) / (P / 2), .0, 1) ** 2 + 1e-4
    w = np.outer(w1, w1).astype(np.float32)
    som, pes = np.zeros((H + P, W + P), np.float32), np.zeros((H + P, W + P), np.float32)
    for k in range(0, len(centros), 8):
        L = [np.concatenate([T._ent(bb[y:y + P, x:x + P]), gg[None, y:y + P, x:x + P] * 2 - 1]) for x, y in centros[k:k + 8]]
        for (x, y), o in zip(centros[k:k + 8], rede.run(None, {"x": np.stack(L).astype(np.float32)})[0][:, 0]):
            som[y:y + P, x:x + P] += o * w
            pes[y:y + P, x:x + P] += w
    som, pes = som[B:B + H, B:B + W], pes[B:B + H, B:B + W]
    t = np.clip(pes / .02, 0, 1)
    return som / np.maximum(pes, 1e-6) * t + p * (1 - t)


def fechar_baia(g):
    """Vão de mesa cercado pela caixa aberta e pela luva, com saída estreita: conta como item, igual à 1.7.
    Abrir esse vão mordia faixa clara da luva, e na foto pronta ele sai branco de qualquer jeito."""
    k = T.partes(g)
    H, W = k.shape
    k = cv2.resize(k, (W // 2, H // 2), interpolation=cv2.INTER_NEAREST)     # metade do tamanho: 4 vezes mais rápido
    tam = max(k.shape)
    p = round(tam * .016)
    q = cv2.copyMakeBorder(k, p, p, p, p, cv2.BORDER_CONSTANT)
    novo = np.zeros(k.shape, bool)
    for r in (.004, .0065, .01, .014):                      # largura da saída: a menor que já tampa
        r = round(tam * r)
        f = cv2.morphologyEx(q, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1,) * 2))
        cheio = np.zeros_like(f)
        cv2.drawContours(cheio, cv2.findContours(f, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], -1, 1, -1)
        n, c, st, _ = cv2.connectedComponentsWithStats(cheio & (1 - q), connectivity=4)
        fora = cv2.dilate(1 - cheio, np.ones((3, 3), np.uint8)) > 0
        for j in range(1, n):
            x, y, w, h, ar = st[j]
            z = c[y:y + h, x:x + w] == j
            if ar > .0008 * tam * tam and ar > 8 * int((z & fora[y:y + h, x:x + w]).sum()) ** 2:
                novo |= (c == j)[p:-p, p:-p]
        if novo.any():
            break
    if not novo.any():
        return g
    novo = cv2.dilate(cv2.resize(novo.astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST), np.ones((3, 3), np.uint8)) > 0
    return np.where(novo, np.maximum(g, .98), g).astype(np.float32)


class TratadorDVD(T.Tratador):
    LADO_REDE = 448        # a primeira rede de DVDs foi treinada neste tamanho
    AVISO = None           # o aviso comum pegava 2 das 17 falhas de DVD; o daqui, 9
    MUDOU = 12.5           # px a 1500: faixa mais grossa entre o que as redes viram e o recorte final

    def __init__(self, pasta_modelos):
        o = ort.SessionOptions()
        o.enable_cpu_mem_arena = False
        o.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)  # deixa o PC livre para o SGI

        def s(n):
            # lê em bytes: caminhos com acento falham em algumas bibliotecas no Windows
            with open(os.path.join(pasta_modelos, n), "rb") as f:
                return ort.InferenceSession(f.read(), o, providers=["CPUExecutionProvider"])
        self.livro, self.borda, self.maior = s("dvd-inteiro.onnx"), s("dvd-borda.onnx"), s("dvd-maior.onnx")

    def beirada(self, b, g):
        # segundo olhar no item inteiro, a 512 px, com outra rede: uma corrige a mordida da outra
        v = (T.passo1(self.maior, b, 512) + T.passo1(self.maior, b[:, ::-1], 512)[:, ::-1]) / 2
        g = (g + v) / 2
        self.visto = T.partes(g)
        p = T.conter(T.passo2(self.borda, b, g), g)
        p = fechar_baia(T.conter(segunda_volta(self.borda, b, p, g), g))
        self.torto = []
        self.discos = [e for e, _ in disco.achar(b, p, avisos=self.torto)]          # disco solto sai redondo e inteiro
        return disco.refazer(p, self.discos)

    def acabar(self, lab, g):
        return disco.acabar(self._acabar, lab, g, self.discos)

    def _acabar(self, lab, g):
        cs, notas = super().acabar(lab, g)
        return [cortar_sombra(c, max(g.shape)) for c in cs], notas

    def mascara(self, a):
        try:
            m, duvidas = super().mascara(a)
        except T.FotoInvalida as e:
            raise T.FotoInvalida(str(e).replace("livro", "DVD")) from e
        m = fechar_mordida(a, m)
        h, w = self.visto.shape
        if "confira o recorte" not in duvidas:
            f = cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA) > 127
            if duvida.grosso((self.visto > 0) ^ f) > self.MUDOU:
                duvidas.insert(0, "confira o recorte")
        if self.torto and "confira o recorte" not in duvidas:
            duvidas.insert(0, "confira o recorte")
        return m, [d.replace("livro", "DVD") for d in duvidas]
