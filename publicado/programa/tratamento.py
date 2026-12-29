"""Tratamento da foto de um livro: endireita, recorta, acerta luz/cor e monta o quadrado branco.

Nada aqui redesenha o livro: riscos, manchas, amassados e amarelado continuam como na foto.
"""
import io
import logging
import os

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageCms, ImageOps

import duvida
import filtro

Image.MAX_IMAGE_PIXELS = 260_000_000
LADO = 1500          # tamanho final (px)
MARGEM = 26          # respiro branco em volta (px)
BRANCO_ALVO = 232.0  # claridade que o fundo da mesa deve ter depois do ajuste

_MEDIA = np.array([123.675, 116.28, 103.53], np.float32)
_DESVIO = np.array([58.395, 57.12, 57.375], np.float32)


class FotoInvalida(Exception):
    pass


def abrir(dados):
    """Bytes -> imagem BGR em pé, já em sRGB. O giro do EXIF vira pixel de verdade."""
    try:
        im = Image.open(io.BytesIO(dados))
        im.draft("RGB", (3000, 3000))      # foto de 108/200 MP: já abre reduzida
        icc = im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im)
        im.load()
        if icc and im.mode == "RGB":
            try:
                im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                               ImageCms.createProfile("sRGB"))
            except ImageCms.PyCMSError:
                pass
        im = im.convert("RGB")
    except Exception as e:
        raise FotoInvalida("Não consegui abrir esta foto") from e
    if min(im.size) < 300:
        raise FotoInvalida("Foto pequena demais")
    a = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
    m = max(a.shape[:2])
    if m > 3000:
        a = cv2.resize(a, None, fx=3000 / m, fy=3000 / m, interpolation=cv2.INTER_AREA)
    return a


# ---------- recorte ----------
# Duas redes pequenas, treinadas só com livros: a primeira acha o livro inteiro; a segunda encosta na borda.
_M, _D = np.float32([.485, .456, .406]), np.float32([.229, .224, .225])
P = 192


def _ent(b):
    return ((b[..., ::-1].astype(np.float32) / 255 - _M) / _D).transpose(2, 0, 1)


def passo1(rede, b, lado=320):
    """Onde está o livro inteiro (0..1), no tamanho de b."""
    H, W = b.shape[:2]
    s = lado / max(H, W)
    tam = max(32, round(W * s)), max(32, round(H * s))
    if lado != 320:                          # 320 continua exatamente como era
        tam = tuple(max(32, 16 * round(v / 16)) for v in tam)
    x = _ent(cv2.resize(b, tam, interpolation=cv2.INTER_AREA))[None]
    g = rede.run(None, {"x": x.astype(np.float32)})[0][0, 0]
    return cv2.resize(g, (W, H), interpolation=cv2.INTER_LINEAR)


def partes(g, lim=.5):
    """Livro (ou livros) encontrados: maior parte e as que têm tamanho de livro; sem buracos."""
    m = (g > lim).astype(np.uint8)
    n, r, st, _ = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return m
    mx = st[1:, 4].max()
    k = np.isin(r, [j for j in range(1, n) if st[j, 4] >= .25 * mx]).astype(np.uint8)
    f = np.zeros_like(k)
    cv2.drawContours(f, cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], -1, 1, -1)
    return f


def passo2(rede, b, g):
    """Refaz a beirada em tamanho cheio, em janelas ao longo do contorno."""
    H, W = b.shape[:2]
    m = partes(g)
    B = P // 2
    bb = cv2.copyMakeBorder(b, B, B, B, B, cv2.BORDER_REPLICATE)
    gg = cv2.copyMakeBorder(g, B, B, B, B, cv2.BORDER_REPLICATE)
    centros = []
    for c in cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        c = c[:, 0].astype(np.float32)
        if len(c) < 60:
            continue
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(c, -1, 0) - c, axis=1))])
        n = max(4, int(np.ceil(s[-1] / 88)))
        i = np.searchsorted(s, np.arange(n) * s[-1] / n).clip(0, len(c) - 1)
        centros += [tuple(int(v) for v in q) for q in c[i]]
    w1 = np.clip(1 - np.abs(np.arange(P) - (P - 1) / 2) / (P / 2), .0, 1) ** 2 + 1e-4
    w = np.outer(w1, w1).astype(np.float32)
    som, pes = np.zeros((H + P, W + P), np.float32), np.zeros((H + P, W + P), np.float32)
    for k in range(0, len(centros), 8):
        L = [np.concatenate([_ent(bb[y:y + P, x:x + P]), gg[None, y:y + P, x:x + P] * 2 - 1]) for x, y in centros[k:k + 8]]
        for (x, y), o in zip(centros[k:k + 8], rede.run(None, {"x": np.stack(L).astype(np.float32)})[0][:, 0]):
            som[y:y + P, x:x + P] += o * w
            pes[y:y + P, x:x + P] += w
    som, pes = som[B:B + H, B:B + W], pes[B:B + H, B:B + W]
    t = np.clip(pes / .02, 0, 1)
    return som / np.maximum(pes, 1e-6) * t + m * (1 - t)


def conter(p, g):
    """A segunda rede só encosta na borda. Se ela fugir para longe do livro que a primeira achou
    (sombra numa parede áspera), aquele pedaço inteiro sai. Sem fuga, devolve p sem tocar em nada."""
    tam, livro = max(g.shape), partes(g)
    d = cv2.distanceTransform(1 - livro, cv2.DIST_L2, 5)
    n, r = cv2.connectedComponents(((p > .5) & (d > tam * .002)).astype(np.uint8))
    fuga = np.unique(r[(r > 0) & (d > tam * .009)])
    if not len(fuga):
        return p
    k = cv2.dilate(np.isin(r, fuga).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    return np.where(k, np.minimum(p, g), p).astype(np.float32)


# ---------- acabamento: lados inteiros, cantos de verdade ----------
def _ler(img, x, y):
    return cv2.remap(img, x.astype(np.float32), y.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _cruz(p, d, q, e):
    det = d[0] * e[1] - d[1] * e[0]
    if abs(det) < .05 * np.linalg.norm(d) * np.linalg.norm(e) + 1e-6: return None
    w = q - p
    return p + d * (w[0] * e[1] - w[1] * e[0]) / det


def _juntar(c, tam):
    """Lado comprido que só ondula alguns pixels é um lado só: troca a ondulação pela curva suave."""
    p = cv2.approxPolyDP(c[:, None], tam * .0055, True)[:, 0]
    n, N = len(p), len(c)
    if n < 5:
        return c
    pos = sorted(int(np.argmin(np.abs(c - q).sum(1))) for q in p)
    feitos = []
    for i in range(n):
        for k in range(min(n - 3, 9), 1, -1):
            a, b = pos[i], pos[(i + k) % n]
            idx = (a + np.arange((b - a) % N + 1)) % N
            w = c[idx]
            L = float(np.linalg.norm(w[-1] - w[0]))
            if L < tam * .15:
                continue
            u = (w[-1] - w[0]) / L
            t, y = (w - w[0]) @ u / L, (w - w[0]) @ np.array([-u[1], u[0]])
            g = np.ones_like(t)
            for _ in range(8):
                f = np.polyfit(t, y, 2, w=g)
                r = np.abs(y - np.polyval(f, t))
                g = 1 / np.maximum(r, 1.)
            if r.max() < tam * .0085 and (r > 3.5).mean() < .3 and abs(f[0]) / 4 < tam * .02:
                feitos.append((L, idx, w[0] + u * (t * L)[:, None] + np.array([-u[1], u[0]]) * np.polyval(f, t)[:, None]))
                break
    c, usado = c.copy(), np.zeros(N, bool)
    for L, idx, novo in sorted(feitos, key=lambda z: -z[0]):
        if usado[idx[2:-2]].any():
            continue
        c[idx] = novo
        usado[idx] = True
    return c.astype(np.float32)


def vertices(c, tam):
    """Cantos do contorno, sentido horário na tela."""
    ar, h = cv2.contourArea(c), cv2.convexHull(c)
    if ar / max(cv2.contourArea(h), 1) > .992:
        c = h
    c = _juntar(c[:, 0].astype(np.float32), tam)
    p = cv2.approxPolyDP(c[:, None], tam * .0055, True)[:, 0].astype(np.float32)
    mudou = True
    while mudou and len(p) > 4:                        # lados muito curtos viram um canto só
        mudou = False
        L = np.linalg.norm(np.roll(p, -1, 0) - p, axis=1)
        i = int(L.argmin())
        if L[i] < tam * .011:
            j = (i + 1) % len(p)
            q = (p[i] + p[j]) / 2
            a, b = p[i - 1], p[(j + 1) % len(p)]
            z = _cruz(a, p[i] - a, b, p[j] - b)
            if z is not None and np.linalg.norm(z - q) < tam * .012:
                q = z
            p[i] = q
            p = np.delete(p, j, 0)
            mudou = True
    while len(p) > 4:                                  # quebra falsa no meio de um lado reto ou levemente curvo
        d0, d1 = p - np.roll(p, 1, 0), np.roll(p, -1, 0) - p
        an = np.degrees(np.abs(np.arctan2(d0[:, 0] * d1[:, 1] - d0[:, 1] * d1[:, 0], (d0 * d1).sum(1))))
        i = int(an.argmin())
        if an[i] > 7:
            break
        p = np.delete(p, i, 0)
    i = 0
    while i < len(p) and len(p) > 5:                   # degrau de poucos pixels entre dois trechos do mesmo lado
        n = len(p)
        a, b, c, d = p[i - 1], p[i], p[(i + 1) % n], p[(i + 2) % n]
        u, v = b - a, d - c
        lu, lv = np.linalg.norm(u), np.linalg.norm(v)
        par = abs(u[0] * v[1] - u[1] * v[0]) / max(lu * lv, 1e-6)
        fora = abs((c - b)[0] * v[1] - (c - b)[1] * v[0]) / max(lv, 1e-6)
        if min(lu, lv) > tam * .04 and max(lu, lv) > tam * .2 and u @ v > 0 and par < .12 and fora < tam * .008 and np.linalg.norm(c - b) < tam * .04:
            p = np.delete(p, [i, (i + 1) % n], 0)
            i = 0
            continue
        i += 1
    if cv2.contourArea(p[:, None], True) < 0:
        p = p[::-1]
    return p


def _campos(lab, g):
    """Gradientes da foto (3 canais) e da certeza das redes."""
    s = lambda z: (cv2.Sobel(z, cv2.CV_32F, 1, 0, ksize=3) / 8, cv2.Sobel(z, cv2.CV_32F, 0, 1, ksize=3) / 8)
    return [s(lab[..., i]) for i in range(3)], s(cv2.GaussianBlur(g, (0, 0), 2.2))


def _provas(G, X, Y, nx, ny):
    """Para cada posição: borda na foto (0..1) e borda segundo as redes (0..1)."""
    e = np.zeros(X.shape, np.float32)
    for gx, gy in G[0]:
        d = _ler(gx, X, Y) * nx + _ler(gy, X, Y) * ny
        e += d * d
    e = np.sqrt(e)
    ru = np.minimum(np.median(e, 1, keepdims=True), 1.2)
    f = np.clip((e - 1.2 * ru - .2) / (2. + 1.5 * ru), 0, 1)
    r = np.clip(-(_ler(G[1][0], X, Y) * nx + _ler(G[1][1], X, Y) * ny) / .13, 0, 1)
    return f, r


def _lado(G, a, b, R, tam, k0=0.):
    """Melhor reta/curva suave o(t)=c0+c1*u+c2*(u²-1/3) para o lado a->b."""
    L = float(np.linalg.norm(b - a))
    u = (b - a) / L
    n = np.array([u[1], -u[0]], np.float32)
    M = int(np.clip(L / 5, 16, 260))
    m = min(.2, 9 / L + .015)
    t = np.linspace(m, 1 - m, M)
    s = 2 * t - 1
    of = np.arange(-R - 10, R + 11, dtype=np.float32)
    K = len(of)
    base = a + u * (t * L)[:, None] + n * (k0 * (s * s - 1))[:, None]      # parte da curva já conhecida
    f, r = _provas(G, base[:, None, 0] + n[0] * of, base[:, None, 1] + n[1] * of, n[0], n[1])
    v = cv2.GaussianBlur(.5 * f * (.35 + .65 * cv2.dilate(r, np.ones((1, 7)))) + .6 * r, (3, 1), .8)
    lin = np.arange(M)

    def nota(c0, c1, c2):
        o = c0[:, None] + c1[:, None] * s + c2[:, None] * (s * s - 1 / 3)
        j = np.clip(np.rint(o + R + 10).astype(np.int32), 0, K - 1)
        return v[lin, j].mean(1) - .0012 * np.abs(c1) - .002 * np.abs(c2)
    A0, A1 = [x.ravel() for x in np.meshgrid(np.arange(-R, R + 1, 1.), np.arange(-R, R + 1, 1.5))]
    best = (-9, 0, 0, 0)
    C2 = (np.arange(-R, R + .1, 1.5) if k0 else np.arange(-24, 24.1, 2.)) if L > tam * .15 else np.zeros(1)
    for c2 in C2:
        q = nota(A0, A1, np.full(len(A0), c2))
        i = int(q.argmax())
        if q[i] > best[0]:
            best = (q[i], A0[i], A1[i], c2)
    D = np.arange(-1.5, 1.6, .5)
    d0, d1, d2 = [x.ravel() for x in np.meshgrid(D, D, D if len(C2) > 1 else [0.])]
    q = nota(best[1] + d0, best[2] + d1, best[3] + d2)
    i = int(q.argmax())
    c = (best[1] + d0[i], best[2] + d1[i], best[3] + d2[i])
    j = np.clip(np.rint(c[0] + c[1] * s + c[2] * (s * s - 1 / 3) + R + 10).astype(int), 0, K - 1)
    c = (c[0] - k0 * 2 / 3, c[1], c[2] + k0)
    return c, float(np.maximum(f, r)[lin, j].mean())


class Lado:
    def __init__(s, a, b, c=(0, 0, 0)):
        s.a, s.b, s.c = a, b, c; s.L = float(np.linalg.norm(b - a)); s.u = (b - a) / s.L; s.n = np.array([s.u[1], -s.u[0]], np.float32)
    def __call__(s, t):
        t = np.atleast_1d(np.asarray(t, np.float32)); w = np.clip(2 * t - 1, -1.15, 1.15)
        o = s.c[0] + s.c[1] * (2 * t - 1) + s.c[2] * (w * w - 1 / 3)
        return s.a + s.u * (t * s.L)[:, None] + s.n * o[:, None]

def fecha(ls, tam=1500):
    """Cruza lados vizinhos e devolve o contorno denso, sem nunca dobrar sobre si."""
    n = len(ls); ini, fim = [0.] * n, [1.] * n
    for i in range(n):
        p, q = ls[i], ls[(i + 1) % n]
        t1, t2 = 1., 0.
        for _ in range(8):
            A, B = p([t1, t1 + .01]), q([t2, t2 + .01]); z = _cruz(A[0], A[1] - A[0], B[0], B[1] - B[0])
            if z is None: break
            t1 += float((z - A[0]) @ (A[1] - A[0]) / ((A[1] - A[0]) @ (A[1] - A[0]))) * .01
            t2 += float((z - B[0]) @ (B[1] - B[0]) / ((B[1] - B[0]) @ (B[1] - B[0]))) * .01
            t1, t2 = float(np.clip(t1, .6, 1.4)), float(np.clip(t2, -.4, .4))
        lim = max(10., .012 * tam)
        d = max(abs(t1 - 1) * p.L, abs(t2) * q.L)
        if d > lim or np.linalg.norm(p(t1)[0] - q(t2)[0]) > 3:      # não se cruzam ali perto: une as pontas, sem inventar canto
            t1, t2 = 1., 0.
        fim[i], ini[(i + 1) % n] = t1, t2
    pts, canto, N = [], [], 0
    for i in range(n):
        if fim[i] <= ini[i]: ini[i], fim[i] = .45, .55
        k = max(3, int(ls[i].L * (fim[i] - ini[i]) / 3)); pts.append(ls[i](np.linspace(ini[i], fim[i], k, endpoint=False))); canto.append(N); N += k
    return np.concatenate(pts).astype(np.float32), canto


def _caminho(G, p, canto, notas, tam):
    """Segue a borda real bem perto dos lados; nos cantos e desgastes tem mais liberdade."""
    seg = np.linalg.norm(np.roll(p, -1, 0) - p, axis=1)
    ac = np.concatenate([[0], np.cumsum(seg)])
    n = max(80, int(ac[-1] / 2))
    s = np.linspace(0, ac[-1], n, endpoint=False)
    fech = np.vstack([p, p[:1]])
    q = np.stack([np.interp(s, ac, fech[:, i]) for i in (0, 1)], 1).astype(np.float32)
    sc = ac[np.array(canto)]
    d = np.min(np.abs((s[:, None] - sc[None] + ac[-1] / 2) % ac[-1] - ac[-1] / 2), 1)
    qual = np.array(notas)[np.searchsorted(sc, s, side="right") - 1]
    r = 6
    g = cv2.getGaussianKernel(6 * r + 1, r).ravel()
    e = np.concatenate([q[-3 * r:], q, q[:3 * r]])
    sm = np.stack([np.convolve(e[:, i], g, "valid") for i in (0, 1)], 1)
    t = np.roll(sm, -2, 0) - np.roll(sm, 2, 0)
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-6)
    nr = np.stack([t[:, 1], -t[:, 0]], 1).astype(np.float32)
    A, B = int(tam * .016), int(tam * .01)
    of = np.arange(-A, B + .1, 1, np.float32)
    K = len(of)
    f, re = _provas(G, q[:, None, 0] + nr[:, None, 0] * of, q[:, None, 1] + nr[:, None, 1] * of, nr[:, :1], nr[:, 1:])
    v = .5 * f * (.35 + .65 * cv2.dilate(re, np.ones((1, 7)))) + .6 * re
    v = cv2.blur(np.vstack([v[-3:], v, v[:3]]), (1, 7))[3:-3]
    solto = np.exp(-(d / (tam * .016)) ** 2)[:, None]
    peso = (.10 * (1 - solto) + .008 * solto) * np.clip((qual[:, None] - .25) / .5, .25, 1)
    ca = -v + peso * np.minimum(np.abs(of), 7)
    ca = np.vstack([ca[-60:], ca, ca[:60]]).astype(np.float32)
    M = len(ca)
    acu, vt = ca[0].copy(), np.zeros((M, K), np.int16)
    inf = np.full(1, 1e9, np.float32)
    for i in range(1, M):
        o = np.stack([np.concatenate([inf, acu[:-1] + .12]), acu, np.concatenate([acu[1:] + .12, inf])])
        b = o.argmin(0)
        vt[i] = np.arange(K) + b - 1
        acu = ca[i] + o[b, np.arange(K)]
    j = int(acu.argmin())
    cam = np.empty(M, int)
    for i in range(M - 1, -1, -1):
        cam[i] = j
        j = vt[i, j]
    o = of[cam]
    o = np.median(np.stack([np.roll(o, i) for i in range(-3, 4)]), 0)
    o = np.convolve(o, cv2.getGaussianKernel(13, 2.2).ravel(), "same")[60:-60]
    return (q + nr * o[:, None]).astype(np.float32)


def _limpar(k, tam):
    """Tira farpas (sombra na quina da mesa) e tapa mordidas rasas nos lados em pé, que num livro são retos."""
    el = lambda n: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))
    z = max(5, round(tam * .009)) | 1
    ab = cv2.morphologyEx(cv2.copyMakeBorder(k, z, z, z, z, cv2.BORDER_REPLICATE), cv2.MORPH_OPEN, el(z))[z:-z, z:-z]
    k = partes(np.minimum(k, cv2.dilate(ab, el(z))).astype(np.float32))
    for c in cv2.findContours(k.copy(), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        if len(c) < 50:
            continue
        c = cv2.approxPolyDP(c, .8, True)
        h = cv2.convexHull(c, returnPoints=False)
        try:
            d = cv2.convexityDefects(c, np.sort(h, axis=0)[::-1])
        except cv2.error:
            continue
        for a, b, _, fundo in (d.reshape(-1, 4) if d is not None else []):
            p, q = c[a, 0], c[b, 0]
            v = np.abs(q - p)
            if 1.5 < fundo / 256 < tam * .0095 and v[1] > tam * .03 and v[0] < .3 * v[1]:
                i = np.arange(a, b + 1) if b > a else np.r_[np.arange(a, len(c)), np.arange(0, b + 1)]
                cv2.fillPoly(k, [c[i]], 1)
    return k


def acabar(lab, g):
    """Contornos finais (um por livro separado) e nota de nitidez da borda de cada lado."""
    tam = max(g.shape)
    G = _campos(lab, g)
    out, notas = [], []
    for c in cv2.findContours(_limpar(partes(g), tam), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        if cv2.contourArea(c) < tam * tam * .01:
            continue
        v, curvas = vertices(c, tam), None
        for passo, R in enumerate((int(tam * .008), 5)):
            ls, ns = [], []
            for i in range(len(v)):
                a, b = v[i], v[(i + 1) % len(v)]
                if np.linalg.norm(b - a) < 8:
                    continue
                k, q = _lado(G, a, b, R, tam, curvas[i] if curvas and i < len(curvas) else 0.)
                if q < .3:
                    k = (0, 0, 0)
                ls.append(Lado(a, b, k))
                ns.append(q)
            p, canto = fecha(ls, tam)
            if passo == 0:
                v, curvas = p[canto], [l.c[2] or 1e-6 for l in ls]
        out.append(_caminho(G, p, canto, ns, tam))
        notas.append([(round(q, 2), round(l.L / tam, 2)) for q, l in zip(ns, ls)])
    return out, notas


class Tratador:
    AVISO = None           # limite do aviso de dúvida (duvida.py), um por categoria; None = desligado
    LADO_REDE = 320        # tamanho em que a primeira rede vê a foto; muda por categoria
    LADO_CORTE = 1500      # o contorno é procurado neste tamanho e aplicado na foto cheia

    def __init__(self, pasta_modelos):
        o = ort.SessionOptions()
        o.enable_cpu_mem_arena = False
        o.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)  # deixa o PC livre para o SGI

        def s(n):
            # lê em bytes: caminhos com acento falham em algumas bibliotecas no Windows
            with open(os.path.join(pasta_modelos, n), "rb") as f:
                return ort.InferenceSession(f.read(), o, providers=["CPUExecutionProvider"])
        self.livro, self.borda = s("livro.onnx"), s("borda.onnx")

    def beirada(self, b, g):
        return conter(passo2(self.borda, b, conter(passo2(self.borda, b, g), g)), g)

    def acabar(self, lab, g):
        return acabar(lab, g)          # CD, DVD e LP têm regras a mais (cd.py, dvd.py, lp.py)

    def mascara(self, a):
        """Máscara 0..255 no tamanho da foto + lista de dúvidas."""
        duvidas = []
        H, W = a.shape[:2]
        s = self.LADO_CORTE / max(H, W)
        b = cv2.resize(a, (round(W * s), round(H * s)), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
        h, w = b.shape[:2]
        # 1) o livro inteiro, visto duas vezes (normal e espelhado): as duas precisam concordar
        g1 = passo1(self.livro, b, self.LADO_REDE)
        g2 = passo1(self.livro, b[:, ::-1], self.LADO_REDE)[:, ::-1]
        g = (g1 + g2) / 2
        m1, m2 = partes(g1), partes(g2)
        if partes(g).mean() < .06:
            raise FotoInvalida("Não encontrei um livro na foto")
        incerto = (m1 & m2).sum() < .965 * max(int((m1 | m2).sum()), 1)
        # 2) a beirada em tamanho cheio; a segunda volta parte do resultado da primeira
        p = self.beirada(b, g)
        k = partes(p)
        if k.mean() < .05:
            raise FotoInvalida("Não encontrei um livro na foto")
        kg = partes(g)
        incerto |= (k & kg).sum() < .955 * max(int((k | kg).sum()), 1)
        # 3) lados retos ou em curva suave, encostados na borda da foto
        lab = cv2.cvtColor(cv2.GaussianBlur(b, (0, 0), 1.1).astype(np.float32) / 255, cv2.COLOR_BGR2LAB)
        cs, notas = self.acabar(lab, p)
        q = np.zeros((H, W), np.uint8)
        e = np.float32([W / w, H / h])
        for c in cs:
            cv2.fillPoly(q, [np.round(((c + .5) * e - .5) * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
        # tira farpas finas (mais estreitas que uns 3 px do resultado), sem arredondar os cantos
        z = max(3, round(max(H, W) / 430)) | 1
        el = lambda n: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))
        q = np.minimum(q, cv2.dilate(cv2.morphologyEx(q, cv2.MORPH_OPEN, el(z)), el(z)))
        # trava: o acabamento só pode mexer na beirada; se mexeu demais, vale o contorno das redes
        kf = cv2.resize(p * k, (W, H), interpolation=cv2.INTER_LINEAR)
        if not cs or ((q > 127) != (kf > .5)).sum() > .02 * (kf > .5).sum():
            q = np.round(np.clip((kf - .5) * 3 + .5, 0, 1) * 255).astype(np.uint8)
            incerto = True
        fracos = sum(L for n in notas for v, L in n if v < .4)
        if self.AVISO is not None and not incerto:
            incerto = duvida.nota(b, g1, g2, p, q) > self.AVISO
        if incerto or fracos > .4:
            duvidas.append("confira o recorte")
        area = (q > 127).mean()
        if area > .9:
            duvidas.append("livro muito perto da câmera")
        x, y, cw, ch = cv2.boundingRect((q > 127).astype(np.uint8))
        z = max(6, max(H, W) // 220)
        if x <= z or y <= z or x + cw >= W - z or y + ch >= H - z:
            duvidas.append("livro cortado na borda da foto")
        self.clara = self.capa_clara(a, q)
        return q, duvidas

    @staticmethod
    def capa_clara(a, q):
        """A beirada do item tem quase a cor da mesa? Então a foto pronta ganha uma sombra leve."""
        el = np.ones((max(9, max(q.shape) // 90) | 1,) * 2, np.uint8)
        dq = (q > 127).astype(np.uint8)
        lb = cv2.cvtColor(a, cv2.COLOR_BGR2LAB)
        di = (dq > 0) & (cv2.erode(dq, el) == 0)
        fo = (dq == 0) & (cv2.dilate(dq, el) > 0)
        return bool(di.any() and fo.any() and np.linalg.norm(np.median(lb[di], 0) - np.median(lb[fo], 0)) < 22)

    # ---------- luz e cor ----------
    @staticmethod
    def cor(a, m):
        """Usa o fundo branco como referência; o papel do livro nunca é usado, então o amarelado fica."""
        H, W = m.shape
        e = max(9, W // 60) | 1
        fora = cv2.dilate(m, np.ones((e, e), np.uint8)) == 0
        if fora.mean() < .03:
            return a, 'enquadre com um pouco de fundo branco em volta'
        px = a[fora].astype(np.float32)
        px = px[::max(1, len(px) // 200000)]
        L = px @ np.array([.114, .587, .299], np.float32)
        a0, a1 = np.percentile(L, [45, 92])
        ref = np.median(px[(L >= a0) & (L <= a1)], axis=0)
        luz = float(ref @ np.array([.114, .587, .299], np.float32))
        if luz < 70 or ref.max() / max(ref.min(), 1) > 1.45:
            return a, 'cor não padronizada: use fundo branco e boa luz'
        # 1) neutraliza a cor da lâmpada; 2) clareia só a luminosidade, sem reforçar a cor do livro
        neutro = np.clip(luz / ref, .85, 1.18)
        lut = np.clip(np.round(np.arange(256, dtype=np.float32)[:, None] * neutro[None]), 0, 255).astype(np.uint8)[None]
        lab = cv2.cvtColor(cv2.LUT(a, lut), cv2.COLOR_BGR2LAB)
        v = np.arange(256, dtype=np.float32) * float(np.clip(BRANCO_ALVO / luz, .92, 2.0))
        j = 215.0                # suaviza só o topo, para não estourar capa clara
        v = np.where(v > j, j + (254 - j) * (1 - np.exp(-(v - j) / (254 - j))), v)
        lab[..., 0] = cv2.LUT(lab[..., 0], np.clip(np.round(v), 0, 255).astype(np.uint8))
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR), 'foto escura: acenda mais luz' if luz < 125 else ''

    # ---------- montagem ----------
    @staticmethod
    def montar(a, m, sombra, margem=MARGEM):
        ys, xs = np.where(m > 127)
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        util = LADO - 2 * margem
        s = util / max(x1 - x0, y1 - y0)
        tx = LADO / 2 - s * (x0 + x1) / 2
        ty = LADO / 2 - s * (y0 + y1) / 2
        # cor da borda: leva a cor de dentro do livro para fora, evitando halo do fundo
        dentro = cv2.erode(m, np.ones((9, 9), np.uint8)) > 250
        fx = np.where(dentro[..., None], a, 0).astype(np.uint8)
        peso = cv2.blur(dentro.astype(np.float32), (17, 17))
        esp = cv2.blur(fx, (17, 17)).astype(np.float32) / np.maximum(peso, 1e-3)[..., None]
        # na borda, só troca o pixel que parece mais com a mesa do que com o livro (desgaste claro fica)
        fr = cv2.dilate(m, np.ones((5, 5), np.uint8)) == 0
        pf = cv2.blur(fr.astype(np.float32), (31, 31))
        mesa = cv2.blur(np.where(fr[..., None], a, 0).astype(np.float32), (31, 31)) / np.maximum(pf, 1e-3)[..., None]
        faixa = (~dentro) & (peso > .01) & (m > 0)
        af = a.astype(np.float32)
        dm, dl = np.linalg.norm(af - mesa, axis=2), np.linalg.norm(af - esp, axis=2)
        croma = af.max(2) - af.min(2)
        faixa &= (m < 128) | (((dm < 45) | (croma < 26)) & (dm < 2.2 * dl) & (croma < 48) & (pf > .01) & (dl > 14))
        faixa |= (m == 0) & (peso > .01)
        a = a.copy()
        a[faixa] = np.clip(esp[faixa], 0, 255).astype(np.uint8)
        if s < 1:
            nw, nh = round(a.shape[1] * s), round(a.shape[0] * s)
            a = cv2.resize(a, (nw, nh), interpolation=cv2.INTER_AREA)
            m = cv2.resize(m, (nw, nh), interpolation=cv2.INTER_AREA)
            M = np.array([[1, 0, tx], [0, 1, ty]], np.float32)
        else:
            M = np.array([[s, 0, tx], [0, s, ty]], np.float32)
        L = cv2.warpAffine(a, M, (LADO, LADO), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
        A = cv2.warpAffine(m, M, (LADO, LADO), flags=cv2.INTER_LINEAR, borderValue=0)
        A = cv2.GaussianBlur(A, (0, 0), .7)
        # fundo branco puro; só a capa clara ganha uma sombra leve, senão a borda dela some no branco
        q = cv2.resize(A, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA)
        s1 = cv2.warpAffine(cv2.GaussianBlur(q, (0, 0), 4), np.float32([[1, 0, 1], [0, 1, 2.5]]), q.shape[::-1])
        S = cv2.resize(s1, (LADO, LADO), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255 * .24
        b = np.clip(np.minimum(np.arange(LADO), np.arange(LADO)[::-1]) / 22.0, 0, 1).astype(np.float32)
        S *= b[None] * b[:, None] * (1.0 if sombra else 0.0)
        fundo = 255 * (1 - S)[..., None]
        al = A.astype(np.float32)[..., None] / 255
        out = np.clip(L * al + fundo * (1 - al), 0, 255)
        return np.round(out).astype(np.uint8), A

    def tratar(self, dados, margem=MARGEM):
        """Devolve (jpeg_bytes, duvidas)."""
        a = abrir(dados)
        m, duvidas = self.mascara(a)
        self.ultima = m                  # guardada pelo programa, para "Corrigir recorte" partir dela
        return self.terminar(a, m, self.clara, duvidas, margem)

    def terminar(self, a, m, clara, duvidas=(), margem=MARGEM):
        """Da máscara à foto pronta: luz, cor, montagem e filtro. Não guarda nada em self: pode rodar em paralelo."""
        duvidas = list(duvidas)
        x, y, w, h = cv2.boundingRect((m > 127).astype(np.uint8))
        cz = cv2.cvtColor(a[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
        cz = cv2.resize(cz, None, fx=900 / max(w, h), fy=900 / max(w, h), interpolation=cv2.INTER_AREA)
        if cv2.Laplacian(cz, cv2.CV_64F).var() < 45:
            duvidas.append("foto pode estar tremida")
        b, aviso = self.cor(a, m)
        if aviso:
            duvidas.append(aviso)
        pronta, A = self.montar(b, m, clara, margem)
        try:
            pronta = filtro.aplicar(pronta, A)      # só depois de tudo pronto; se falhar, vale a foto sem filtro
        except Exception:
            logging.getLogger("sebo").exception("filtro de cor")
        return salvar(pronta), duvidas


def inteira(dados):
    """Sem recorte: a foto toda, em pé, dentro do quadrado branco."""
    a = abrir(dados)
    s = LADO / max(a.shape[:2])
    a = cv2.resize(a, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)[:LADO, :LADO]
    q = np.full((LADO, LADO, 3), 255, np.uint8)
    y, x = (LADO - a.shape[0]) // 2, (LADO - a.shape[1]) // 2
    q[y:y + a.shape[0], x:x + a.shape[1]] = a
    return salvar(q)


def salvar(bgr):
    """JPEG sem EXIF, abaixo de 2 MB (limite da Shopee)."""
    im = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    for q in (93, 88, 82, 75):
        b = io.BytesIO()
        im.save(b, "JPEG", quality=q, subsampling=0)
        if b.tell() < 1_950_000:
            break
    return b.getvalue()
