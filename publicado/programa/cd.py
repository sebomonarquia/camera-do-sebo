"""Recorte de CDs: caixa fechada, caixa aberta e discos soltos.

Usa o mesmo tratamento dos livros (luz, cor, filtro e montagem), só com duas redes próprias, treinadas
com CDs, e uma regra a mais para disco solto. Nada aqui muda o recorte dos livros.
"""
import os

import cv2
import numpy as np
import onnxruntime as ort

import disco
import tratamento as T


def _discos(cs, k, G):
    """Peça redonda vira elipse perfeita, encostada na borda da foto. Devolve os contornos."""
    out = []
    tam = max(k.shape)
    n, r = cv2.connectedComponents(k)
    for j in range(1, n):
        m = (r == j).astype(np.uint8)
        if m.sum() < tam * tam * .01:
            continue
        c = max(cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)
        e = _elipse(c[:, 0].astype(np.float32), m)
        if e is not None:
            out.append(_encostar(e, G, tam))
    if not out:
        return cs
    # tira do acabamento comum o que já saiu como disco
    f = np.zeros_like(k)
    for c in out:
        cv2.fillPoly(f, [np.round(c).astype(np.int32)], 1)
    resto = []
    for c in cs:
        q = np.zeros_like(k)
        cv2.fillPoly(q, [np.round(c).astype(np.int32)], 1)
        if (q & f).sum() < .5 * q.sum():
            resto.append(c)
    return resto + out


def separar(p):
    """Disco preso à caixa (ou a outro disco) por uma ponte estreita: abre o vão. Sem ponte, devolve o próprio p."""
    k, tam = T.partes(p), max(p.shape)
    z = round(tam * .06) | 1
    el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (z, z))
    n, r = cv2.connectedComponents(k)
    m = cv2.erode(k, el, borderValue=0)      # sem a beirada, a ponte some e cada peça fica com o seu miolo
    nm, rm = cv2.connectedComponents(m)
    corte = np.zeros_like(k)
    for j in range(1, n):
        nucleos = [i for i in np.unique(rm[(r == j) & (rm > 0)]) if (rm == i).sum() > tam * tam * .008]
        if len(nucleos) < 2:
            continue
        for i in nucleos:
            f = cv2.dilate((rm == i).astype(np.uint8), el)
            e = _elipse(max(cv2.findContours(f, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)[:, 0].astype(np.float32), f)
            if e is None:
                continue
            cx, cy, a, c, g = e
            for folga, v in ((tam * .006, 1), (tam * .001, 0)):
                o = np.zeros_like(k)
                cv2.ellipse(o, ((cx, cy), (2 * (a + folga), 2 * (c + folga)), np.rad2deg(g)), 1, -1)
                corte = corte | o if v else corte & (1 - o)
    if not corte.any():
        return p
    return np.where(corte > 0, 0, p).astype(np.float32)


def _elipse(c, m):
    p = c
    for _ in range(4):
        (cx, cy), (a, b), g = cv2.fitEllipseDirect(p[:, None])
        if min(a, b) < 20 or max(a, b) > 2.2 * min(a, b):
            return None
        d = _dist(c, cx, cy, a / 2, b / 2, np.deg2rad(g))
        p = c[np.abs(d) < max(2., np.percentile(np.abs(d), 80))]
        if len(p) < 60:
            return None
    f = np.zeros_like(m)
    cv2.ellipse(f, ((cx, cy), (a, b), g), 1, -1)
    if (f & m).sum() < .965 * (f | m).sum():
        return None
    return cx, cy, a / 2, b / 2, np.deg2rad(g)


def _dist(c, cx, cy, a, b, g):
    q = (c - [cx, cy]) @ np.array([[np.cos(g), -np.sin(g)], [np.sin(g), np.cos(g)]])
    r = np.hypot(q[:, 0] / a, q[:, 1] / b)
    return (r - 1) * np.linalg.norm(q, axis=1) / np.maximum(r, 1e-6)


def _pontos(e, n=720):
    cx, cy, a, b, g = e
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    x, y = a * np.cos(t), b * np.sin(t)
    nx, ny = np.cos(t) / a, np.sin(t) / b
    s = np.hypot(nx, ny)
    nx, ny = nx / s, ny / s
    c, s = np.cos(g), np.sin(g)
    return (np.stack([cx + c * x - s * y, cy + s * x + c * y], 1).astype(np.float32),
            np.stack([c * nx - s * ny, s * nx + c * ny], 1).astype(np.float32))


def _encostar(e, G, tam):
    """Ajuste fino da elipse na borda da foto; se não melhorar, fica a das redes."""
    p, n = _pontos(e)
    R = max(4, int(tam * .004))
    of = np.arange(-R - 8, R + 9, dtype=np.float32)
    f, r = T._provas(G, p[:, None, 0] + n[:, None, 0] * of, p[:, None, 1] + n[:, None, 1] * of, n[:, :1], n[:, 1:])
    v = (.5 * f * (.35 + .65 * cv2.dilate(r, np.ones((1, 7)))) + .6 * r)[:, 8:-8]
    j = v.argmax(1)
    bom = v[np.arange(len(j)), j] > .35
    if bom.mean() > .5:
        q = (p + n * of[8:-8][j][:, None])[bom]
        for _ in range(4):
            (cx, cy), (a, b), g = cv2.fitEllipseDirect(q[:, None])
            d = np.abs(_dist(q, cx, cy, a / 2, b / 2, np.deg2rad(g)))
            q = q[d < max(1.2, np.percentile(d, 85))]
        z, _ = _pontos((cx, cy, a / 2, b / 2, np.deg2rad(g)))
        if np.abs(_dist(z, *e)).max() < R + 1:
            return z
    return p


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
        cv2.circle(de, tuple(int(x) for x in v), int(tam * .022), 0, -1)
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


def apoiado(c, tam):
    """Disco apoiado na frente da capa e passando para baixo dela: abaixo da linha da caixa só existe o
    disco, que é redondo. O resto ali é a sombra dele na mesa, e sai."""
    q = np.array([c[(c @ np.float32(v)).argmax()] for v in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    a, b = q[3], q[2]
    L = float(np.linalg.norm(b - a))
    if L < .3 * tam or abs(b[1] - a[1]) > .15 * L or not .7 < L / max(1., np.linalg.norm(q[0] - a)) < 1.5:
        return c
    u = (b - a) / L
    y = (c - a) @ np.array([-u[1], u[0]], np.float32)            # > 0: abaixo da linha
    z = c[y > .008 * tam]
    if y.max() < .025 * tam or len(z) < 60:
        return c
    # círculo visto quase de frente (a altura muda poucos por cento), pela maioria dos pontos
    g, melhor = np.random.default_rng(5), None
    for k in (.94, .97, 1., 1.03, 1.06):
        w = z.astype(np.float64) * [1, k]
        for _ in range(250):
            p = w[g.choice(len(w), 3, replace=False)]
            A = np.c_[2 * p, np.ones(3)]
            if abs(np.linalg.det(A)) < tam * 2:
                continue
            x, yc, t = np.linalg.solve(A, (p ** 2).sum(1))
            r2 = t + x * x + yc * yc
            if not (.39 * L) ** 2 < r2 < (.55 * L) ** 2:
                continue
            v = np.exp(-((np.hypot(w[:, 0] - x, w[:, 1] - yc) - r2 ** .5) / (tam * .0012)) ** 2).sum()
            if melhor is None or v > melhor[0]:
                melhor = v, x, yc / k, 2 * r2 ** .5, k
    if melhor is None or melhor[0] < .4 * len(z):
        return c
    _, cx, cy, d1, k = melhor
    d2, an = d1 / k, 0
    m = np.zeros((int(c[:, 1].max()) + 3, int(c[:, 0].max()) + 3), np.uint8)
    cv2.fillPoly(m, [np.round(c).astype(np.int32)], 1)
    pode = np.zeros_like(m)
    f = tam * .0012
    cv2.ellipse(pode, ((cx, cy), (d1 + 2 * f, d2 + 2 * f), an), 1, -1)
    n = np.array([-u[1], u[0]])
    a, b = a + n * f - u * tam, b + n * f + u * tam
    cv2.fillPoly(pode, [np.round([a, b, b - n * 2 * tam, a - n * 2 * tam]).astype(np.int32)], 1)
    novo = m & pode
    if (m.sum() - novo.sum()) > .04 * m.sum() or m.sum() - novo.sum() < 1e-4 * m.sum():
        return c
    novo = cv2.morphologyEx(novo, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    return max(cv2.findContours(novo, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)[:, 0].astype(np.float32)


class TratadorCD(T.Tratador):
    def __init__(self, pasta_modelos):
        o = ort.SessionOptions()
        o.enable_cpu_mem_arena = False
        o.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)

        def s(n):
            with open(os.path.join(pasta_modelos, n), "rb") as f:
                return ort.InferenceSession(f.read(), o, providers=["CPUExecutionProvider"])
        self.livro, self.borda = s("cd-inteiro.onnx"), s("cd-borda.onnx")

    def beirada(self, b, g):
        p = super().beirada(b, g)
        q = separar(p)
        if q is not p:                       # soltou um disco: a borda dos dois lados do vão é refeita
            p = separar(T.conter(T.passo2(self.borda, b, q), q))
        # o miolo é sempre cheio: capa branca ou plástico transparente não abre buraco
        k = T.partes(p)
        z = max(5, round(max(k.shape) * .012)) | 1
        p = np.maximum(p, cv2.erode(k, np.ones((z, z), np.uint8), borderValue=1).astype(np.float32))
        # disco mordido, serrilhado ou grudado na caixa volta a ser inteiro, pela borda que aparece na foto
        self.torto = []
        self.discos = [e for e, _ in disco.achar(b, p, avisos=self.torto)]
        return disco.refazer(p, self.discos)

    def acabar(self, lab, g):
        return disco.acabar(self._acabar, lab, g, self.discos)

    def _acabar(self, lab, g):
        cs, notas = T.acabar(lab, g)
        cs = _discos(cs, T._limpar(T.partes(g), max(g.shape)), T._campos(lab, g))
        return [apoiado(aprumar(c, max(g.shape)), max(g.shape)) for c in cs], notas

    def mascara(self, a):
        m, duvidas = super().mascara(a)
        if self.torto and "confira o recorte" not in duvidas:
            duvidas.insert(0, "confira o recorte")
        return m, [d.replace("livro", "CD") for d in duvidas]


def cantos(m):
    """Os 4 cantos (cima-esq., cima-dir., baixo-dir., baixo-esq.) da caixa fechada, na escala da máscara.
    None se não for um quadrilátero só: caixa aberta, disco, disco apoiado para fora da capa."""
    k = (m > 127).astype(np.uint8)
    cs = [c for c in cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0] if cv2.contourArea(c) > .002 * k.size]
    if len(cs) != 1:
        return None
    c, h = cs[0], cv2.convexHull(cs[0])
    q = None
    for e in np.arange(.02, .09, .005):
        p = cv2.approxPolyDP(h, e * cv2.arcLength(h, True), True)
        if len(p) == 4:
            q = p[:, 0].astype(np.float32)
            break
    if q is None:
        return None
    # reta de cada lado pelos pontos do contorno, longe dos cantos (que são arredondados)
    pts, L = c[:, 0].astype(np.float32), []
    for i in range(4):
        a, b = q[i], q[(i + 1) % 4]
        d = float(np.linalg.norm(b - a))
        u = (b - a) / d
        t, y = (pts - a) @ u / d, (pts - a) @ np.array([-u[1], u[0]], np.float32)
        s = pts[(t > .1) & (t < .9) & (np.abs(y) < d * .03)]
        if len(s) < 20:
            return None
        vx, vy, x, y = cv2.fitLine(s[:, None], cv2.DIST_HUBER, 0, .01, .01).ravel()
        L.append((np.array([x, y]), np.array([vx, vy])))
    z = [T._cruz(*L[i - 1], *L[i]) for i in range(4)]
    if any(v is None for v in z):
        return None
    z = np.float32(z)
    f = np.zeros_like(k)
    cv2.fillConvexPoly(f, np.round(z).astype(np.int32), 1)
    if (f & k).sum() < .975 * (f | k).sum():
        return None
    s, d = z.sum(1), z[:, 0] - z[:, 1]
    o = np.float32([z[s.argmin()], z[d.argmax()], z[s.argmax()], z[d.argmin()]])
    lar, alt = np.linalg.norm(o[1] - o[0]), np.linalg.norm(o[3] - o[0])
    return o if .95 < lar / alt < 1.4 else None      # caixa de CD tem 142 x 125 mm; aberta passa de 2
