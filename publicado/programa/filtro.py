"""Filtro de cor, a última etapa: deixa o livro mais vivo depois de todo o recorte e de toda a edição.

Só mexe onde há livro: o fundo branco sai idêntico. Os números abaixo foram aprovados olhando as fotos; não mudar sem mostrar.
"""
import cv2
import numpy as np

COR, PRETO, MEIO, CURVA, CLAREZA, EXTRA = .24, .85, .55, .16, .10, .27
_lab = lambda i: cv2.cvtColor(i.astype(np.float32) / 255, cv2.COLOR_BGR2LAB)


def filtro(im, A):
    """Cor e contraste, só onde há livro (A > 0). Cor apagada ganha mais do que cor forte; papel amarelado quase não muda."""
    L, a, b = cv2.split(_lab(im))
    pr = min(np.percentile(L[A > 250], .7) * PRETO, 14.)
    q = cv2.resize(L, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA)
    g = cv2.resize(cv2.bilateralFilter(q, -1, 14, 9), L.shape[::-1])
    L = L + CLAREZA * np.clip(L - g, -12, 12) * np.clip((97 - L) / 25, 0, 1)
    C, h = np.hypot(a, b), np.degrees(np.arctan2(b, a))
    x = np.clip((L - pr) / (100 - pr), 0, 1)
    x = x - CURVA * np.sin(2 * np.pi * x) / (2 * np.pi)
    x = x + MEIO * (1 - .85 * np.clip((C - 20) / 45, 0, 1)) * x * (1 - x) * x * (1 - x) * 4
    L = x * 100
    am = np.exp(-((h - 82) / 22) ** 2) * np.clip((40 - C) / 15, 0, 1)      # papel amarelado
    n = np.clip((C - 5) / 12, 0, 1)                                       # neutros nao ganham cor
    k = 1 + COR * n * (1 - np.clip((C - 45) / 45, 0, 1) * .75) * (1 - .55 * am)
    k = k + EXTRA * n * (1 - .88 * np.clip((C - 25) / 40, 0, 1)) * (1 - am)
    o = cv2.cvtColor(cv2.merge([L, a * k, b * k]).astype(np.float32), cv2.COLOR_LAB2BGR)
    cz = np.clip(o @ np.float32([.0722, .7152, .2126]), 0, 1)[..., None]
    d = o - cz
    s = np.minimum(np.where(d > 1e-6, (1 - cz) / np.maximum(d, 1e-6), 9),
                   np.where(d < -1e-6, cz / np.maximum(-d, 1e-6), 9)).min(2, keepdims=True)
    o = cz + d * np.minimum(s, 1)
    w = A[..., None].astype(np.float32) / 255
    r = np.round(im * (1 - w) + np.clip(o, 0, 1) * 255 * w).astype(np.uint8)
    r[A == 0] = im[A == 0]
    return r


def dobra(im, m):
    """Linha da quina lombada/capa (x de cima, y, x de baixo, y) ou None. Supoe lombada a esquerda."""
    c = max(cv2.findContours(m, 0, 2)[0], key=cv2.contourArea)
    h = cv2.approxPolyDP(cv2.convexHull(c), 7, True)[:, 0]
    h = h[np.argsort(h[:, 0])]
    y0, y1 = h[:, 1].min(), h[:, 1].max()
    t, b = [p for p in h if p[1] < y0 + 16][0], [p for p in h if p[1] > y1 - 22][0]
    lab = cv2.GaussianBlur(_lab(im), (0, 0), 2)
    ys, best = np.arange(120, 1380, 6), None
    for dt in range(-28, 13, 2):
        for db in range(-12, 13, 2):
            x = t[0] + dt + (b[0] + db - t[0] - dt) * (ys - t[1]) / (b[1] - t[1])
            xi = np.rint(x).astype(int)
            if xi.min() < 10 or xi.max() > im.shape[1] - 10 or t[0] + dt < h[0][0] + 12:
                continue
            d = np.abs(lab[ys, xi + 5] - lab[ys, xi - 5]).sum(1)
            s = np.median(np.minimum(d, 70)) - .03 * (abs(dt) + abs(db))
            if best is None or s > best[0]:
                best = (s, t[0] + dt, t[1], b[0] + db, b[1])
    return best and best[1:]


def lombada_a_vista(m, q):
    """A linha achada é mesmo a quina de uma lombada à esquerda? Na dúvida, não: a foto fica só com o filtro de cor."""
    xs = np.flatnonzero(m.any(0))
    x0, larg = xs[0], xs[-1] - xs[0]
    xt, yt, xb, yb = q
    if larg < 100 or m[:, x0 + int(.88 * larg)].sum() > .95 * (yb - yt):
        return False                                   # lombada à vista = quina mais perto da câmera, logo mais alta que o outro lado
    ys = np.array([y for y in range(120, 1380, 6) if m[y].any()])
    if len(ys) < 60:
        return False
    borda, linha = m[ys].argmax(1), xt + (xb - xt) * (ys - yt) / (yb - yt)
    dentro = linha >= borda
    if dentro.sum() < 30 or np.percentile((linha - borda)[dentro], 95) > .22 * larg:
        return False                                   # larga demais: a linha caiu no meio da capa
    torta = np.degrees(np.arctan((xb - xt) / (yb - yt)) - np.arctan(np.polyfit(ys[5:-5], borda[5:-5], 1)[0]))
    return bool(abs(torta) < 4)                        # a quina corre junto da borda do livro


def comparar(im, m, q):
    """Cor mediana da lombada e da capa, linha a linha, e quais linhas tem a mesma tinta."""
    xt, yt, xb, yb = q
    lab, S, K = _lab(im), [], []
    for y in np.arange(90, 1400, 4):
        x = int(round(xt + (xb - xt) * (y - yt) / (yb - yt)))
        l = np.flatnonzero(m[y, :x])
        if len(l) < 8:
            S.append([np.nan] * 3); K.append([np.nan] * 3)
            continue
        w = x - l[0]
        S.append(np.median(lab[y - 1:y + 2, l[0] + max(4, w // 5):x - max(3, w // 8)].reshape(-1, 3), 0))
        K.append(np.median(lab[y - 1:y + 2, x + 30:x + 75].reshape(-1, 3), 0))
    S, K = np.array(S), np.array(K)
    cs, ck = np.hypot(S[:, 1], S[:, 2]), np.hypot(K[:, 1], K[:, 2])
    dh = np.hypot(S[:, 1] / np.maximum(cs, 1) - K[:, 1] / np.maximum(ck, 1), S[:, 2] / np.maximum(cs, 1) - K[:, 2] / np.maximum(ck, 1))
    ok = (np.abs(S[:, 0] - K[:, 0]) < 22) & (((cs > 12) & (ck > 12) & (dh < .35)) | ((cs <= 12) & (ck <= 12)))
    return S, K, ok


def lombada(im, r, A):
    m = (A > 127).astype(np.uint8)
    q = dobra(im, m)
    if q is None or not lombada_a_vista(m, q):
        return r
    xt, yt, xb, yb = q
    S, K, ok = comparar(r, m, q)
    D = float(np.clip(.85 * np.median((S - K)[ok, 0]), 3, 17)) if ok.sum() > 25 else 13.
    yy, xx = np.mgrid[0:r.shape[0], 0:r.shape[1]].astype(np.float32)
    linha = xt + (xb - xt) * (yy - yt) / (yb - yt)
    lado = 1 / (1 + np.exp(np.clip((xx - linha) / 2.5, -30, 30)))
    lab = _lab(r)
    lab[..., 0] -= D * np.interp(lab[..., 0], [0, 30, 75, 100], [0, 1, 1, .25]).astype(np.float32) * lado
    c = ok & (np.hypot(S[:, 1], S[:, 2]) > 12)
    if c.sum() > 25:                                   # devolve a tinta desbotada pela luz
        hs, hk = np.degrees(np.arctan2(S[c, 2], S[c, 1])), np.degrees(np.arctan2(K[c, 2], K[c, 1]))
        giro, h0 = float(np.clip(np.median((hk - hs + 180) % 360 - 180), -22, 22)), float(np.median(hs))
        cs, ck = np.hypot(S[c, 1], S[c, 2]), np.hypot(K[c, 1], K[c, 2])
        ganho = float(np.clip(np.median(ck / cs), 1, 1.5))
        h, C = np.degrees(np.arctan2(lab[..., 2], lab[..., 1])), np.hypot(lab[..., 1], lab[..., 2])
        p = np.exp(-(((h - h0 + 180) % 360 - 180) / 25) ** 2) * np.clip((C - 6) / 14, 0, 1) * lado
        h = np.radians(h + giro * p)
        C = np.maximum(C, np.minimum(C * (1 + (ganho - 1) * p), float(np.median(ck))))
        lab[..., 1], lab[..., 2] = C * np.cos(h), C * np.sin(h)
    w = A[..., None].astype(np.float32) / 255
    s = np.round(r * (1 - w) + np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2BGR), 0, 1) * 255 * w).astype(np.uint8)
    fora = (A == 0) | (xx > linha + 25)
    s[fora] = r[fora]
    return s


def aplicar(im, A):
    """im = foto pronta (LADO x LADO, BGR); A = máscara do livro 0..255 que montar() usou."""
    return lombada(im, filtro(im, A), A)
