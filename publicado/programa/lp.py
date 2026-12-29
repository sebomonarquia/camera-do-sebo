"""Recorte de LPs: capas (dentro ou fora do plástico), discos e capas duplas abertas.

Mesmo tratamento dos livros (luz, cor, filtro e montagem), com duas redes próprias, treinadas com LPs.
A mais: disco vira elipse perfeita e a capa quadrada é endireitada, para preencher a foto inteira.
Nada aqui muda o recorte dos livros.
"""
import logging
import os

import cv2
import numpy as np
import onnxruntime as ort

import disco
import tratamento as T

FOLGA = .0022        # quanto a beirada da capa passa do quadrado, para não sobrar fio branco


# ---------- disco ----------
def _dist(c, e):
    cx, cy, a, b, g = e
    q = (c - [cx, cy]) @ np.array([[np.cos(g), -np.sin(g)], [np.sin(g), np.cos(g)]])
    r = np.hypot(q[:, 0] / a, q[:, 1] / b)
    return (r - 1) * np.linalg.norm(q, axis=1) / np.maximum(r, 1e-6)


def _ajuste(p, corte, minimo):
    """Elipse que passa pelos pontos, ignorando os que fogem."""
    e, todos = None, p
    for _ in range(5):
        if len(p) < 60:
            return None
        (cx, cy), (a, b), g = cv2.fitEllipseDirect(p[:, None].astype(np.float32))
        if not min(a, b) > 20 or max(a, b) > 1.6 * min(a, b):
            return None
        e = cx, cy, a / 2, b / 2, np.deg2rad(g)
        d = np.abs(_dist(todos, e))
        p = todos[d < max(minimo, np.percentile(d, corte))]
    return e


def _pontos(e, n=1080):
    cx, cy, a, b, g = e
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    x, y, nx, ny = a * np.cos(t), b * np.sin(t), np.cos(t) / a, np.sin(t) / b
    s = np.hypot(nx, ny)
    c, k = np.cos(g), np.sin(g)
    return (np.stack([cx + c * x - k * y, cy + k * x + c * y], 1).astype(np.float32),
            np.stack([c * nx - k * ny, k * nx + c * ny], 1).astype(np.float32) / s[:, None].astype(np.float32))


def _disco(k, G):
    """Se a peça k é um disco, devolve a elipse encostada na borda da foto; senão, None."""
    c = max(cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)
    e = _ajuste(c[:, 0].astype(np.float32), 80, 2.)
    if e is None:
        return None
    f = np.zeros_like(k)
    cv2.ellipse(f, ((e[0], e[1]), (2 * e[2], 2 * e[3]), np.rad2deg(e[4])), 1, -1)
    if (f & k).sum() < .965 * (f | k).sum():
        return None
    for R in (max(4, int(max(k.shape) * .005)), 4):
        p, n = _pontos(e)
        of = np.arange(-R - 8, R + 9, dtype=np.float32)
        f, r = T._provas(G, p[:, None, 0] + n[:, None, 0] * of, p[:, None, 1] + n[:, None, 1] * of, n[:, :1], n[:, 1:])
        v = (.5 * f * (.35 + .65 * cv2.dilate(r, np.ones((1, 7)))) + .6 * r)[:, 8:-8]
        j = v.argmax(1)
        bom = v[np.arange(len(j)), j] > .35
        if bom.mean() < .5:
            break
        z = _ajuste((p + n * of[8:-8][j][:, None])[bom], 85, 1.2)
        if z is None or np.abs(_dist(_pontos(z)[0], e)).max() > 2 * R:
            break
        e = z
    return e


# ---------- capa endireitada ----------
def _reta(p):
    """Reta por mínimos quadrados que ignora os pontos que fogem (rasgo, canto gasto)."""
    x0, u = p.mean(0), None
    w = np.ones(len(p))
    for _ in range(12):
        x0 = (p * w[:, None]).sum(0) / w.sum()
        u = np.linalg.svd((p - x0) * np.sqrt(w)[:, None], full_matrices=False)[2][0]
        w = 1 / np.maximum(np.abs((p - x0) @ np.array([-u[1], u[0]])), 1.)
    return x0, u


def _cantos(m):
    """Os 4 cantos da capa (sentido horário, a partir do de cima à esquerda), ou None se não for uma capa só."""
    cs = cv2.findContours((m > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
    if len(cs) != 1:
        return None
    h = cv2.convexHull(cs[0])
    if cv2.contourArea(cs[0]) < .97 * cv2.contourArea(h):
        return None
    lado = np.sqrt(cv2.contourArea(h))
    for e in np.arange(.01, .12, .004):
        q = cv2.approxPolyDP(h, e * lado, True)[:, 0].astype(np.float64)
        if len(q) <= 4:
            break
    if len(q) != 4:
        return None
    c = cs[0][:, 0].astype(np.float64)
    if cv2.contourArea(q.astype(np.float32), True) < 0:
        q = q[::-1]
    for _ in range(2):
        rs = []
        for k in range(4):
            a, b = q[k], q[(k + 1) % 4]
            L = np.linalg.norm(b - a)
            u = (b - a) / L
            t, d = (c - a) @ u / L, np.abs((c - a) @ np.array([-u[1], u[0]]))
            p = c[(t > .05) & (t < .95) & (d < .035 * L)]
            if len(p) < .6 * L:
                return None
            rs.append(_reta(p))
        n = []
        for k in range(4):
            z = T._cruz(rs[k - 1][0], rs[k - 1][1], rs[k][0], rs[k][1])
            if z is None or np.linalg.norm(z - q[k]) > .06 * lado:
                return None
            n.append(z)
        q = np.array(n)
    L = np.linalg.norm(np.roll(q, -1, 0) - q, axis=1)
    larg, alt = (L[0] + L[2]) / 2, (L[1] + L[3]) / 2
    if not .84 < larg / alt < 1.19 or L.min() < .72 * L.max():      # só capa quadrada; capa dupla aberta fica como está
        return None
    if not .965 < cv2.contourArea(cs[0]) / cv2.contourArea(q.astype(np.float32)) < 1.02:
        return None
    return np.roll(q, -int((q.sum(1)).argmin()), 0)


def endireitar(a, m):
    """Capa vista um pouco de lado vira quadrado certo. Devolve (foto, máscara) ou None se não for capa."""
    q = _cantos(m)
    if q is None:
        return None
    N, B = 2 * T.LADO, 60
    H = cv2.getPerspectiveTransform(np.float32([(0, 0), (1, 0), (1, 1), (0, 1)]), q.astype(np.float32)).astype(np.float64)
    c = max(cv2.findContours((m > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)
    r = cv2.perspectiveTransform(c.astype(np.float64), np.linalg.inv(H))[:, 0]
    # a lente curva um pouco os lados: mede a barriga de cada um (até 1,5%) e desfaz
    pol = []
    for i, v in ((0, 0.), (0, 1.), (1, 0.), (1, 1.)):       # esquerda, direita, cima, baixo
        t, d = r[:, 1 - i], r[:, i] - v
        k = (np.abs(d) < .03) & (t > .03) & (t < .97)
        t, d, w = t[k], d[k], np.ones(k.sum())
        if len(t) < 50:
            return None
        for _ in range(15):
            f = np.polyfit(t, d, 2, w=np.sqrt(w))
            w = 1 / np.maximum(np.abs(d - np.polyval(f, t)), 6e-4)
        pol.append(f if np.abs(np.polyval(f, np.linspace(0, 1, 9))).max() < .015 else np.zeros(3))
    s = ((np.arange(N + 2 * B) - B + .5) / N - .5) * (1 - 2 * FOLGA) + .5
    s = s.astype(np.float32)
    lim = np.clip(s, 0, 1)
    ce, cd, cc, cb = (np.polyval(f, lim).astype(np.float32) for f in pol)
    x = s[None] + (1 - lim)[None] * ce[:, None] + lim[None] * cd[:, None]
    y = s[:, None] + (1 - lim)[:, None] * cc[None] + lim[:, None] * cb[None]
    H = H.astype(np.float32)
    z = H[2, 0] * x + H[2, 1] * y + H[2, 2]
    X, Y = (H[0, 0] * x + H[0, 1] * y + H[0, 2]) / z, (H[1, 0] * x + H[1, 1] * y + H[1, 2]) / z
    a = cv2.remap(a, X, Y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    m = cv2.remap(m, X, Y, cv2.INTER_LINEAR, borderValue=0)
    m[:B], m[-B:], m[:, :B], m[:, -B:] = 0, 0, 0, 0
    # brilho do plástico às vezes faz faltar uma lasca rasa na beirada: a capa vai até ali. Falta funda (rasgo) fica
    c = np.zeros_like(m)
    c[B:-B, B:-B] = 255
    c = cv2.morphologyEx(c, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (29, 29)))
    n, r, st, _ = cv2.connectedComponentsWithStats(((c > 127) & (m < 128)).astype(np.uint8))
    for j in range(1, n):
        x, y, w, h = st[j, :4]
        p = cv2.copyMakeBorder((r[y:y + h, x:x + w] == j).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT)
        if cv2.distanceTransform(p, cv2.DIST_L2, 3).max() < N * .007:
            p = cv2.dilate(cv2.copyMakeBorder(p, 3, 3, 3, 3, cv2.BORDER_CONSTANT), np.ones((5, 5), np.uint8))[4:-4, 4:-4]
            v = m[y:y + h, x:x + w]
            v[p > 0] = np.maximum(v, c[y:y + h, x:x + w])[p > 0]
    return a, m


# ---------- freio na beirada ----------
def _perfil(k, q):
    """Para cada lado da capa, a curva suave da máscara k (distância para fora da reta entre os cantos q)."""
    c = max(cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)[:, 0].astype(np.float64)
    r = []
    for i in range(4):
        a, b = q[i], q[(i + 1) % 4]
        L = np.linalg.norm(b - a)
        u = (b - a) / L
        n = np.array([u[1], -u[0]])
        t, d = (c - a) @ u / L, (c - a) @ n
        s = (t > .05) & (t < .95) & (np.abs(d) < .035 * L)
        t, d = t[s], d[s]
        if len(t) < .6 * L:
            return None
        w = np.ones(len(t))
        for _ in range(12):
            f = np.polyfit(t, d, 2, w=np.sqrt(w))
            w = 1 / np.maximum(np.abs(d - np.polyval(f, t)), .7)
        r.append((a, u, n, L, f))
    return r


def frear(p, g, passa=2., liga=2.5, trecho=.2):
    """Capa dentro de plástico: a segunda rede às vezes vai até a beirada do plástico.
    Onde ela passa da primeira por um bom trecho do lado, vale a primeira."""
    kg, kp = T.partes(g).astype(np.uint8), T.partes(p).astype(np.uint8)
    q = _cantos(kg * 255)
    if q is None or not kp.any():
        return p
    A = _perfil(kg, q)
    if A is None:
        return p
    c = max(cv2.findContours(kp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)[:, 0].astype(np.float64)
    y, x = np.mgrid[:p.shape[0], :p.shape[1]].astype(np.float32)
    o = p
    for a, u, n, L, f in A:
        t, d = (c - a) @ u / L, (c - a) @ n
        s = (t > .03) & (t < .97) & (np.abs(d) < .035 * L)
        t, e = t[s], d[s] - np.polyval(f, t[s])
        w = [np.median(e[k]) for k in ((t >= z) & (t < z + trecho) for z in np.arange(.03, .771, .05)) if k.sum() > 10]
        if not w or max(w) < liga:
            continue
        s = np.clip(((x - a[0]) * u[0] + (y - a[1]) * u[1]) / L, 0, 1)
        d = (x - a[0]) * n[0] + (y - a[1]) * n[1]
        o = np.minimum(o, np.clip(.5 + (np.polyval(f, s) + passa - d) / 2, 0, 1))
    return o.astype(p.dtype)


def alisar(q, fora=3., fundo=.016, raio=.007):
    """Capa sozinha: cada lado é uma curva só. Tira a ponta que passa da curva e fecha a mordida rasa.
    Falta funda (rasgo de verdade) fica como está."""
    c = _cantos(q)
    r = None if c is None else _perfil((q > 127).astype(np.uint8), c)
    if r is None:
        return q
    H, W = q.shape
    lado = np.mean([z[3] for z in r])
    y, x = np.mgrid[:H, :W].astype(np.float32)
    D = np.full((H, W), 1e6, np.float32)            # quanto falta para a beirada, de dentro para fora
    for a, u, n, L, f in r:
        t = np.clip(((x - a[0]) * u[0] + (y - a[1]) * u[1]) / L, 0, 1)
        D = np.minimum(D, np.polyval(f, t).astype(np.float32) - (x - a[0]) * n[0] - (y - a[1]) * n[1])
    o = np.minimum(q, (np.clip(.5 + D + fora * max(H, W) / 3000, 0, 1) * 255).astype(np.uint8))
    k = int(raio * lado) | 1
    borda = lambda z, v: cv2.copyMakeBorder(z.astype(np.uint8), v, v, v, v, cv2.BORDER_CONSTANT, value=0)
    ideal = cv2.morphologyEx(borda(D > 0, k), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1,) * 2))[k:-k, k:-k] > 0
    m, l, st, _ = cv2.connectedComponentsWithStats((ideal & (o < 128)).astype(np.uint8))
    for z in range(1, m):
        X, Y, w, h = st[z, :4]
        b = borda(l[Y:Y + h, X:X + w] == z, 3)
        if 2 * cv2.distanceTransform(b, cv2.DIST_L2, 5).max() < fundo * lado:
            b = cv2.dilate(b, np.ones((3, 3), np.uint8))[3:-3, 3:-3] > 0
            o[Y:Y + h, X:X + w][b & ideal[Y:Y + h, X:X + w]] = 255
    return o


def redondo(a, m):
    """Disco fotografado de lado volta a ser redondo."""
    k = (m > 127).astype(np.uint8)
    cs = cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
    if len(cs) != 1:
        return a, m
    e = _ajuste(cs[0][:, 0].astype(np.float32), 90, 2.)
    if e is None or not .75 < min(e[2], e[3]) / max(e[2], e[3]) < .995:
        return a, m
    f = np.zeros_like(k)
    cv2.ellipse(f, ((e[0], e[1]), (2 * e[2], 2 * e[3]), np.rad2deg(e[4])), 1, -1)
    if (f & k).sum() < .985 * (f | k).sum():
        return a, m
    R = np.array([[np.cos(e[4]), -np.sin(e[4])], [np.sin(e[4]), np.cos(e[4])]])
    r = max(e[2], e[3])
    A = R @ np.diag([r / e[2], r / e[3]]) @ R.T             # estica só no sentido achatado, sem girar o disco
    c = np.array([e[0], e[1]])
    b = int(r * .3)
    M = np.hstack([A, (c - A @ c + b)[:, None]]).astype(np.float32)
    t = (a.shape[1] + 2 * b, a.shape[0] + 2 * b)
    return (cv2.warpAffine(a, M, t, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE),
            cv2.warpAffine(m, M, t, flags=cv2.INTER_LINEAR))


class TratadorLP(T.Tratador):
    AVISO = 2.934          # limite do aviso de dúvida (duvida.py), medido em LPs

    def __init__(self, pasta_modelos):
        o = ort.SessionOptions()
        o.enable_cpu_mem_arena = False
        o.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)

        def s(n):
            with open(os.path.join(pasta_modelos, n), "rb") as f:
                return ort.InferenceSession(f.read(), o, providers=["CPUExecutionProvider"])
        self.livro, self.borda = s("lp-inteiro.onnx"), s("lp-borda.onnx")

    def beirada(self, b, g):
        p = super().beirada(b, g)
        try:
            return frear(p, g)
        except Exception:
            logging.getLogger("sebo").exception("freio da beirada")
            return p

    def mascara(self, a):
        q, duvidas = super().mascara(a)
        self.torto = []
        q = self._discos(a, q)
        if self.torto and "confira o recorte" not in duvidas:
            duvidas.insert(0, "confira o recorte")
        try:
            q = alisar(q)
        except Exception:
            logging.getLogger("sebo").exception("alisar LP")
        return q, [d.replace("livro", "LP") for d in duvidas]

    def _discos(self, a, q):
        """Disco vira elipse perfeita; o resto fica como o acabamento comum deixou."""
        H, W = q.shape
        s = self.LADO_CORTE / max(H, W)
        k = (cv2.resize(q, (round(W * s), round(H * s)), interpolation=cv2.INTER_AREA) > 127).astype(np.uint8)
        n, r, st, _ = cv2.connectedComponentsWithStats(k)
        G = None
        for j in range(1, n):
            if st[j, 4] < k.size * .01:
                continue
            if G is None:
                b = cv2.resize(a, (k.shape[1], k.shape[0]), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
                lab = cv2.cvtColor(cv2.GaussianBlur(b, (0, 0), 1.1).astype(np.float32) / 255, cv2.COLOR_BGR2LAB)
                G = T._campos(lab, cv2.GaussianBlur(k.astype(np.float32), (0, 0), 1))
            p = (r == j).astype(np.uint8)
            e = _disco(p, G)
            if e is None:
                q = self._inteiro(b, p, q, s, self.torto)
                continue
            f = np.zeros_like(q)
            cx, cy, x, y, g = (e[0] + .5) / s - .5, (e[1] + .5) / s - .5, e[2] / s, e[3] / s, e[4]
            cv2.ellipse(f, (round(cx * 16), round(cy * 16)), (round(x * 16), round(y * 16)), np.rad2deg(g), 0, 360, 255, -1, cv2.LINE_AA, 4)
            p = cv2.resize(cv2.dilate(p, np.ones((9, 9), np.uint8)), (W, H), interpolation=cv2.INTER_NEAREST) > 0
            q = np.maximum(np.where(p, 0, q), f).astype(np.uint8)       # mordida das redes no disco também é preenchida
        return q

    @staticmethod
    def _inteiro(b, p, q, s, torto):
        """Disco mordido, serrilhado ou encostado na capa: refaz a volta inteira pela borda da foto."""
        es = [e for e, _ in disco.achar(b, p.astype(np.float32), avisos=torto)]
        if not es:
            return q
        H, W = q.shape
        sai = (p > 0) & (disco.refazer(p.astype(np.float32), es) < .5)
        q = np.where(cv2.resize(sai.astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST) > 0, 0, q).astype(np.uint8)
        for cx, cy, x, y, g in es:
            cv2.ellipse(q, (round(((cx + .5) / s - .5) * 16), round(((cy + .5) / s - .5) * 16)), (round(x / s * 16), round(y / s * 16)),
                        np.rad2deg(g), 0, 360, 255, -1, cv2.LINE_AA, 4)
        return q

    @staticmethod
    def cor(a, m):
        """A referência é só a placa branca: madeira, pano e outros discos em volta não contam."""
        H, W = m.shape
        s = 500 / max(H, W)
        b = cv2.resize(a, (round(W * s), round(H * s)), interpolation=cv2.INTER_AREA).astype(np.float32)
        f = cv2.resize(m, (b.shape[1], b.shape[0]), interpolation=cv2.INTER_AREA) < 2
        mx, mn = b.max(2), b.min(2)
        p = f & (mx < 1.2 * mn + 6)                                     # quase sem cor
        if p.any():
            p &= mx > .62 * np.percentile(mx[p], 92)                    # e claro: sombra e pano escuro saem
        p = cv2.morphologyEx(p.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        c = b[p > 0]
        if len(c) and np.median(c[:, 2]) > 1.12 * np.median(c[:, 0]) and c.mean(1).std() > 15:
            p[:] = 0                                                    # só madeira clara: não serve de branco
        fora = cv2.resize(p, (W, H), interpolation=cv2.INTER_NEAREST) == 0
        return T.Tratador.cor(a, np.maximum(m, fora.astype(np.uint8) * 255))

    def montar(self, a, m, sombra, margem=T.MARGEM):
        """Endireita antes de montar. Se algo falhar, monta como livro."""
        try:
            z = endireitar(a, m)
            a, m = z if z is not None else redondo(a, m)
        except Exception:
            logging.getLogger("sebo").exception("endireitar LP")
        return T.Tratador.montar(a, m, sombra, margem)
