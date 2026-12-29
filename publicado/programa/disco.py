"""Disco solto (CD, DVD, Blu-ray, LP) é redondo: acha a elipse dele mesmo quando o recorte veio mordido,
serrilhado ou grudado na caixa, e refaz a borda inteira. Só usa a foto e o recorte das redes; não roda rede nenhuma.

Regra de segurança: só vale como disco se boa parte do contorno já é redonda E se, onde o recorte teria de crescer,
a foto mostra mesmo uma borda. Capa, caixa e livro não passam nisso e ficam como estavam.
"""
import cv2
import numpy as np

import tratamento as T

N = 360


def dist(c, e):
    """Distância (px) de cada ponto até a elipse; positiva para fora."""
    cx, cy, a, b, g = e
    q = (c - [cx, cy]) @ np.array([[np.cos(g), -np.sin(g)], [np.sin(g), np.cos(g)]])
    r = np.hypot(q[:, 0] / a, q[:, 1] / b)
    return (r - 1) * np.linalg.norm(q, axis=1) / np.maximum(r, 1e-6)


def pontos(e, n=N):
    """Pontos da elipse e a direção para fora em cada um."""
    cx, cy, a, b, g = e
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    x, y, nx, ny = a * np.cos(t), b * np.sin(t), np.cos(t) / a, np.sin(t) / b
    s = np.hypot(nx, ny)
    c, k = np.cos(g), np.sin(g)
    return (np.stack([cx + c * x - k * y, cy + k * x + c * y], 1).astype(np.float32),
            (np.stack([c * nx - k * ny, k * nx + c * ny], 1) / s[:, None]).astype(np.float32))


def cheio(e, forma, folga=0., v=1):
    f = np.zeros(forma, np.uint8)
    p, n = pontos(e, 1440)
    cv2.fillPoly(f, [np.round((p + n * folga) * 16).astype(np.int32)], v, cv2.LINE_8, 4)
    return f


def _elipse(p):
    if len(p) < 30:
        return None
    (cx, cy), (a, b), g = cv2.fitEllipseDirect(p[:, None].astype(np.float32))
    if not np.isfinite([cx, cy, a, b, g]).all() or min(a, b) < 20 or max(a, b) > 1.45 * min(a, b):
        return None
    return cx, cy, a / 2, b / 2, np.deg2rad(g)


def _volta(c, e, tol):
    """Que parte da volta da elipse tem contorno encostado nela (0..1)."""
    j = np.abs(dist(c, e)) < tol
    an = np.arctan2(c[j, 1] - e[1], c[j, 0] - e[0])
    return len(np.unique(((an + np.pi) / (2 * np.pi) * 120).astype(int) % 120)) / 120


def _sortear(c, tam, g):
    """Círculos vistos de lado (achatados em quatro direções) que juntam mais pontos do contorno."""
    bons = []
    for k, z in [(1., 0.)] + [(k, z * np.pi / 6) for k in (.92, .84, .77) for z in range(6)]:
        gira = np.array([[np.cos(z), -np.sin(z)], [np.sin(z), np.cos(z)]])
        w = c @ gira * [1, k]
        i = g.integers(0, len(w), (200, 3))
        A, B, C = w[i[:, 0]], w[i[:, 1]], w[i[:, 2]]
        d = 2 * (A[:, 0] * (B[:, 1] - C[:, 1]) + B[:, 0] * (C[:, 1] - A[:, 1]) + C[:, 0] * (A[:, 1] - B[:, 1]))
        ok = np.abs(d) > tam * 4
        A, B, C, d = A[ok], B[ok], C[ok], d[ok]
        a2, b2, c2 = (A ** 2).sum(1), (B ** 2).sum(1), (C ** 2).sum(1)
        x = (a2 * (B[:, 1] - C[:, 1]) + b2 * (C[:, 1] - A[:, 1]) + c2 * (A[:, 1] - B[:, 1])) / d
        y = (a2 * (C[:, 0] - B[:, 0]) + b2 * (A[:, 0] - C[:, 0]) + c2 * (B[:, 0] - A[:, 0])) / d
        r = np.hypot(A[:, 0] - x, A[:, 1] - y)
        ok = (r > .05 * tam) & (r < .55 * tam)
        x, y, r = x[ok], y[ok], r[ok]
        if not len(r):
            continue
        D = np.abs(np.hypot(w[None, :, 0] - x[:, None], w[None, :, 1] - y[:, None]) - r[:, None])
        # vale a fração da volta, não o número de pontos: disco pequeno não perde para o grande
        nota = np.exp(-(D / (tam * .002)) ** 2).sum(1) / r
        j = int(nota.argmax())
        cx, cy = gira @ [x[j], y[j] / k]
        bons.append((nota[j], (cx, cy, r[j], r[j] / k, z)))
    return [e for _, e in sorted(bons, key=lambda v: -v[0])[:5]]


def _melhor(c, tam, g):
    """A elipse que mais acompanha o contorno, e quanto da volta ela acompanha."""
    melhor = None
    for e in _sortear(c, tam, g):
        for z in (.012, .008, .005, .003, .003):
            n = _elipse(c[np.abs(dist(c, e)) < min(tam * z, .04 * e[2] + 1)])
            if n is None:
                break
            e = n
        else:
            v = _volta(c, e, min(tam * .003, .015 * min(e[2], e[3]) + 1))
            if melhor is None or v > melhor[1]:
                melhor = e, v
    return melhor


def _na_foto(G, e, R):
    """Borda da foto em volta da elipse: força em cada afastamento de -R a R (linhas = volta)."""
    p, n = pontos(e)
    of = np.arange(-R - 8, R + 9, dtype=np.float32)
    f, r = T._provas(G, p[:, None, 0] + n[:, None, 0] * of, p[:, None, 1] + n[:, None, 1] * of, n[:, :1], n[:, 1:])
    # onde as redes viram a beirada, elas dizem qual das bordas da foto é a do disco; na mordida, só a foto fala
    v = .5 * f * (.35 + .65 * cv2.dilate(r, np.ones((1, 7)))) + .6 * r
    v = np.where(r.max(1, keepdims=True) > .3, v, .6 * f)
    return p, n, of[8:-8], f[:, 8:-8], v[:, 8:-8]


def _encostar(G, e, tam):
    """Ajuste fino: a elipse vai para a borda do disco na foto. Se não melhorar, fica como estava."""
    for R in (max(5, int(tam * .005)), max(4, int(tam * .003))):
        p, n, of, _, v = _na_foto(G, e, R)
        j = v.argmax(1)
        bom = v[np.arange(len(j)), j] > .3
        if bom.mean() < .5:
            return e
        q, z = (p + n * of[j][:, None])[bom], None
        for _ in range(5):
            z = _elipse(q)
            if z is None:
                return e
            d = np.abs(dist(q, z))
            q = q[d < max(1.2, np.percentile(d, 85))]
        if np.abs(dist(pontos(z)[0], e)).max() > 1.6 * R:
            return e
        e = z
    return e


def _pela_foto(G, e, c, tam, g):
    """Contorno muito estragado: procura a volta do disco nas bordas da própria foto, em torno do palpite e."""
    R = int(.16 * e[2])
    p, n = pontos(e, 240)
    of = np.arange(-R, R + 1, dtype=np.float32)
    f, _ = T._provas(G, p[:, None, 0] + n[:, None, 0] * of, p[:, None, 1] + n[:, None, 1] * of, n[:, :1], n[:, 1:])
    pico = (f > .3) & (f >= cv2.dilate(f, np.ones((1, 7))))
    i, j = np.nonzero(pico)
    if len(i) < 80:
        return None
    q = (p[i] + n[i] * of[j][:, None]).astype(np.float64)
    if len(q) > 1500:
        q = q[g.choice(len(q), 1500, replace=False)]
    m = _melhor(np.vstack([q, c[np.abs(dist(c, e)) < R]]), tam, g)
    return m and m[0]


def _borda(G, e):
    """Quanto da volta aparece como borda na foto."""
    return (_na_foto(G, e, 4)[3].max(1) > .25).mean()


def achar(b, p, minimo=.38, pista=.2, avisos=None):
    """b: foto; p: certeza das redes (0..1), mesmo tamanho. Devolve [(elipse, volta)] dos discos soltos.
    volta: quanto do contorno já era redondo. avisos recebe um texto se um disco ficou duvidoso."""
    k, tam = T.partes(p), max(p.shape)
    H, W = k.shape
    g, r, G = np.random.default_rng(7), [], None
    for c in cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        if cv2.contourArea(c) < .004 * tam * tam:
            continue
        peca = np.zeros_like(k)
        cv2.drawContours(peca, [c], -1, 1, -1)
        c = c[:, 0].astype(np.float64)
        c = c[(c[:, 0] > 2) & (c[:, 1] > 2) & (c[:, 0] < W - 3) & (c[:, 1] < H - 3)]
        c = c[::max(1, len(c) // 1400)]
        for _ in range(6):
            if len(c) < 60:
                break
            e, volta = _melhor(c, tam, g) or (None, 0)
            if volta < pista:
                break
            if G is None:
                lab = cv2.cvtColor(cv2.GaussianBlur(b, (0, 0), 1.1).astype(np.float32) / 255, cv2.COLOR_BGR2LAB)
                G = T._campos(lab, (p * k).astype(np.float32))
            q = None
            # contorno muito estragado só é procurado pela foto se a peça inteira já é quase o disco: numa caixa
            # sempre cabe um círculo encostado nos lados, e ele não é disco nenhum
            f = cheio(e, k.shape)
            h = cv2.convexHull(c.astype(np.float32))
            quina = cv2.contourArea(h) / max(1., float(np.prod(cv2.minAreaRect(h)[1])))         # disco .79, caixa 1
            so = quina < .87 and (f & peca).sum() > .72 * (f | peca).sum()
            for tenta in (0, 1):
                if volta < minimo if not tenta else not so:
                    continue
                z = e if not tenta else _pela_foto(G, e, c, tam, g)
                if z is None:
                    continue
                z = _encostar(G, z, tam)
                pt, _ = pontos(z)
                if pt.min() < 0 or pt[:, 0].max() > W - 1 or pt[:, 1].max() > H - 1:
                    continue
                dentro = cheio(z, k.shape)
                if (dentro & k).sum() < .72 * dentro.sum() or so and (peca & (1 - dentro)).sum() > .1 * peca.sum():
                    continue
                borda = _borda(G, z)
                x, y = np.round(pt).astype(int).T
                falta = cv2.distanceTransform(1 - k, cv2.DIST_L2, 5)[y, x] > tam * .004
                # contorno já redondo: basta a foto não desmentir. Contorno estragado: a foto tem de mostrar a volta
                if volta > .9 and falta.mean() < .02 and borda > .3 or borda > (.72 if tenta == 0 else .8):
                    q = z
                    break
            if avisos is not None and so and (q is None or volta < .6):
                avisos.append("confira o recorte")
            if q is None:
                c = c[np.abs(dist(c, e)) > tam * .004]
                continue
            c = c[dist(c, q) > tam * .02]
            if not any(np.hypot(q[0] - o[0], q[1] - o[1]) < .5 * o[2] for o, _ in r):
                r.append((q, volta))
    return r


def _lascas(k, es):
    """O que sobra em volta dos discos: lasca estreita ou pequena sai; caixa e capa ficam com a beirada que tinham."""
    tam, todos = max(k.shape), np.zeros_like(k)
    for e in es:
        todos |= cheio(e, k.shape)
    resto = k & (1 - todos)
    z = max(5, round(tam * .022)) | 1
    el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (z, z))
    ab = cv2.morphologyEx(resto, cv2.MORPH_OPEN, el)
    n, r, st, _ = cv2.connectedComponentsWithStats(ab)
    grande = np.isin(r, [j for j in range(1, n) if st[j, 4] > .012 * tam * tam]).astype(np.uint8)
    fica = resto & cv2.dilate(grande, el) if grande.any() else np.zeros_like(k)
    perto = np.zeros_like(k)
    for e in es:
        perto |= cheio(e, k.shape, tam * .035)
    return todos, fica, ((resto > 0) & (fica == 0) & (perto > 0)).astype(np.uint8)


def refazer(p, es):
    """Certeza das redes com cada disco inteiro e sem as lascas em volta dele. O resto (caixa, capa) fica."""
    if not es:
        return p
    todos, _, tira = _lascas(T.partes(p), es)
    q = np.where(tira, 0, p).astype(np.float32)
    return np.where(todos > 0, np.maximum(q, .98), q).astype(np.float32)


def acabar(comum, lab, g, es):
    """Acabamento com discos: caixa e capa saem do acabamento comum, como sempre; cada disco sai como elipse.
    comum(lab, g) devolve (contornos, notas)."""
    cs, notas = comum(lab, g)
    if not es:
        return cs, notas
    fim = []
    for c in cs:
        k = np.zeros(g.shape, np.uint8)
        cv2.fillPoly(k, [np.round(np.asarray(c, np.float32).reshape(-1, 2) * 16).astype(np.int32)], 1, cv2.LINE_8, 4)
        todos, fica, tira = _lascas(k, es)
        if not (k & todos).any():
            fim.append(c)                            # nem encosta num disco: fica exatamente igual
        elif fica.sum() > .008 * max(g.shape) ** 2:
            # caixa encostada num disco: sai só a lasca em volta dele
            m = cv2.GaussianBlur((k & (1 - tira)).astype(np.float32), (0, 0), 1)
            m = (cv2.resize(m, None, fx=4, fy=4, interpolation=cv2.INTER_LINEAR) > .5).astype(np.uint8)
            fim += [(v[:, 0].astype(np.float32) + .5) / 4 - .5 for v in cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
                    if cv2.contourArea(v) > .128 * max(g.shape) ** 2]
    return fim + [pontos(e, 1080)[0] for e in es], notas
