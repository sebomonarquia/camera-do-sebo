"""Tratamento da foto de um livro: endireita, recorta, acerta luz/cor e monta o quadrado branco.

Nada aqui redesenha o livro: riscos, manchas, amassados e amarelado continuam como na foto.
"""
import io
import os

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageCms, ImageOps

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


def _maior_parte(m):
    n, r, st, _ = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return m
    return (r == 1 + int(st[1:, 4].argmax())).astype(np.uint8)


def _tapar(m):
    c, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    f = np.zeros_like(m)
    cv2.drawContours(f, c, -1, 1, -1)
    return f


class Tratador:
    def __init__(self, pasta_modelos):
        o = ort.SessionOptions()
        o.enable_cpu_mem_arena = False
        o.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)  # deixa o PC livre para o SGI

        def s(n):
            # lê em bytes: caminhos com acento falham em algumas bibliotecas no Windows
            with open(os.path.join(pasta_modelos, n), "rb") as f:
                return ort.InferenceSession(f.read(), o, providers=["CPUExecutionProvider"])
        self.achar, self.enc, self.dec = s("u2netp.onnx"), s("sam_enc.onnx"), s("sam_dec.onnx")

    # ---------- recorte ----------
    def _localizar(self, rgb):
        x = cv2.resize(rgb, (320, 320), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        x = (x - np.array([.485, .456, .406], np.float32)) / np.array([.229, .224, .225], np.float32)
        y = self.achar.run(None, {self.achar.get_inputs()[0].name: x.transpose(2, 0, 1)[None]})[0].squeeze()
        certeza = float(np.percentile(y, 99))
        y = (y - y.min()) / max(float(y.max() - y.min()), 1e-6)
        return cv2.resize(y, (rgb.shape[1], rgb.shape[0])), certeza

    def mascara(self, a):
        """Máscara 0/1 no tamanho da foto + lista de dúvidas."""
        duvidas = []
        H, W = a.shape[:2]
        s = 1024 / max(H, W)
        rgb = cv2.cvtColor(cv2.resize(a, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        h, w = min(h, 1024), min(w, 1024)
        rgb = rgb[:h, :w]
        loc, certeza = self._localizar(rgb)
        b = cv2.morphologyEx((loc > .12).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5)))
        n, r, st, _ = cv2.connectedComponentsWithStats(b)
        b = np.isin(r, [j for j in range(1, n) if st[j, 4] > 400]).astype(np.uint8)
        if b.sum() < h * w * .02:
            x0, y0, bw, bh = int(w * .08), int(h * .05), int(w * .84), int(h * .9)
        else:
            x0, y0, bw, bh = cv2.boundingRect(b)
        z = np.zeros((1024, 1024, 3), np.float32)
        z[:h, :w] = (rgb - _MEDIA) / _DESVIO
        emb = self.enc.run(None, {"x": z.transpose(2, 0, 1)[None]})[0]

        def pedir(x0, y0, bw, bh):
            cx = x0 + bw * .52
            p = np.array([[x0, y0], [x0 + bw, y0 + bh], [cx, y0 + bh * .5], [cx, y0 + bh * .3], [cx, y0 + bh * .7]], np.float32)
            lo, q = self.dec.run(None, {"emb": emb, "pc": p[None], "pl": np.array([[2, 3, 1, 1, 1]], np.float32)})
            m = [cv2.resize(l, (1024, 1024), interpolation=cv2.INTER_CUBIC)[:h, :w] for l in lo[0]]
            bons = [j for j in range(len(m)) if q[0][j] > .85] or [int(q[0].argmax())]
            j = max(bons, key=lambda j: (m[j] > 0).sum())
            return m[j], float(q[0][j])
        m, nota = pedir(x0, y0, bw, bh)
        # segunda passada, com a caixa justa do que foi achado
        t = _maior_parte((m > 0).astype(np.uint8))
        if t.sum() > h * w * .03:
            x0, y0, bw, bh = cv2.boundingRect(t)
            m2, nota2 = pedir(max(0, x0 - 4), max(0, y0 - 4), min(w, bw + 8), min(h, bh + 8))
            if nota2 >= nota - .02:
                m, nota = m2, nota2
        g = cv2.resize(m, (W, H), interpolation=cv2.INTER_CUBIC)
        k = _tapar(_maior_parte((g > 0).astype(np.uint8)))
        area = k.mean()
        if area < .06:
            raise FotoInvalida("Não encontrei um livro na foto")
        if nota < .88:
            duvidas.append("recorte incerto")
        if certeza < .6:
            duvidas.append("confira se o livro aparece na foto")
        kp = cv2.dilate(cv2.resize(k, (w, h), interpolation=cv2.INTER_NEAREST), np.ones((25, 25), np.uint8))
        resto = cv2.morphologyEx(((loc > .5) & (kp == 0)).astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
        if resto.mean() > .015:
            duvidas.append("parece haver mais de um livro")
        if area > .9:
            duvidas.append("livro muito perto da câmera")
        c, _ = cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        c = max(c, key=cv2.contourArea)
        if cv2.contourArea(c) / max(cv2.contourArea(cv2.convexHull(c)), 1) < .93:
            duvidas.append("contorno irregular")
        x, y, cw, ch = cv2.boundingRect(c)
        b = max(6, max(H, W) // 220)
        if x <= b or y <= b or x + cw >= W - b or y + ch >= H - b:
            duvidas.append("livro cortado na borda da foto")
        e = max(9, max(H, W) // 90) | 1
        el = np.ones((e, e), np.uint8)
        # fundo com textura (madeira, tecido) engana o ajuste fino: ali vale o contorno do modelo
        cz = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY).astype(np.float32)
        fora = cv2.dilate(k, el) == 0
        rug = np.abs(cz - cv2.GaussianBlur(cz, (0, 0), max(H, W) / 250))[fora]
        liso = not rug.size or float(np.percentile(rug, 75)) < 3.2
        if not liso:
            duvidas.append("fundo com textura: use fundo branco liso")
        q = self._ajustar_borda(a, k, liso)
        # trava de segurança: o ajuste fino só pode mexer na beirada. Se mexeu demais, vale o contorno do modelo
        if ((q > 127) != (k > 0)).sum() > .04 * k.sum():
            q = cv2.GaussianBlur(k * 255, (0, 0), 1.2)
            if "recorte incerto" not in duvidas:
                duvidas.append("recorte incerto")
        dq = (q > 127).astype(np.uint8)
        lab = cv2.cvtColor(a, cv2.COLOR_BGR2LAB)
        di = (dq > 0) & (cv2.erode(dq, el) == 0)
        fo = (dq == 0) & (cv2.dilate(dq, el) > 0)
        if di.any() and fo.any() and np.linalg.norm(np.median(lab[di], 0) - np.median(lab[fo], 0)) < 22:
            duvidas.append("capa clara: confira a borda")
        return q, duvidas

    @staticmethod
    def _ajustar_borda(a, k, liso=True):
        """Encosta o contorno na borda real do livro (caminho de maior contraste, suave)."""
        H, W = k.shape
        lab = cv2.cvtColor(cv2.GaussianBlur(a, (0, 0), 1.6), cv2.COLOR_BGR2LAB).astype(np.float32)
        grad = np.zeros((H, W), np.float32)
        for i in range(3):
            gx, gy = cv2.Sobel(lab[..., i], cv2.CV_32F, 1, 0), cv2.Sobel(lab[..., i], cv2.CV_32F, 0, 1)
            grad += gx * gx + gy * gy
        grad = np.sqrt(grad)
        c, _ = cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        c = max(c, key=cv2.contourArea)[:, 0].astype(np.float32)
        passo, sig = 3, 5
        n = len(c)
        g = cv2.getGaussianKernel(sig * 6 + 1, sig).ravel()
        ext = np.concatenate([c[-sig * 3:], c, c[:sig * 3]])
        suave = np.stack([np.convolve(ext[:, i], g, "valid") for i in range(2)], 1)[:n].astype(np.float32)
        p = suave[::passo]
        t = np.roll(p, -2, 0) - np.roll(p, 2, 0)
        nr = np.stack([t[:, 1], -t[:, 0]], 1)
        nr /= np.maximum(np.linalg.norm(nr, axis=1, keepdims=True), 1e-6)
        R = max(8, round(max(H, W) / 120))
        of = np.arange(-R, R + .1, 1, np.float32)
        px = p[:, None, 0] + nr[:, None, 0] * of
        py = p[:, None, 1] + nr[:, None, 1] * of
        def ler(img, x, y):
            return cv2.remap(img, x.astype(np.float32), y.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        # garante que o deslocamento positivo aponta para fora do livro
        if ler(k.astype(np.float32), px[:, :1], py[:, :1]).mean() < ler(k.astype(np.float32), px[:, -1:], py[:, -1:]).mean():
            nr, px, py = -nr, 2 * p[:, None, 0] - px, 2 * p[:, None, 1] - py
        # cor do fundo logo ao lado de cada ponto (só pixels fora do livro), alisada ao longo da borda
        longe = np.arange(R + 3, 3 * R + 6, 2, np.float32)
        fx = np.clip(p[:, None, 0] + nr[:, None, 0] * longe, 0, W - 1)
        fy = np.clip(p[:, None, 1] + nr[:, None, 1] * longe, 0, H - 1)
        fundo = np.median(ler(lab, fx, fy), axis=1)
        fundo = np.stack([cv2.blur(np.concatenate([fundo[-20:, i], fundo[:, i], fundo[:20, i]])[:, None], (1, 21)).ravel()[20:-20]
                          for i in range(3)], 1)
        dif = np.linalg.norm(ler(lab, px, py) - fundo[:, None], axis=2)
        # tudo que fica fora do corte deve parecer fundo; tudo que fica dentro, não
        x = np.clip((dif - 6) / 9, -.5, 1)
        fora = np.cumsum(x[:, ::-1], 1)[:, ::-1] - x
        v = ler(grad, px, py)
        v = np.minimum(v / (np.percentile(v, 90, axis=1, keepdims=True) + 12), 1.2)
        custo = (.45 * fora - .8 * v + np.where(of < 0, .07, .02) * np.abs(of)).astype(np.float32)
        N, K = custo.shape
        ac, vt = np.empty_like(custo), np.zeros((N, K), np.int32)
        ac[0] = custo[0]
        mv = [-2, -1, 0, 1, 2]
        for i in range(1, N):
            op = np.full((5, K), 1e9, np.float32)
            for q, d in enumerate(mv):
                a0, a1 = max(0, -d), min(K, K - d)
                op[q, a0:a1] = ac[i - 1, a0 + d:a1 + d] + .35 * d * d
            b = op.argmin(0)
            ac[i] = custo[i] + op[b, np.arange(K)]
            vt[i] = np.arange(K) + np.array(mv)[b]
        j = int(ac[-1].argmin())
        cam = np.empty(N, np.int32)
        for i in range(N - 1, -1, -1):
            cam[i] = j
            j = vt[i, j]
        d = of[cam]
        ext = np.concatenate([d[-6:], d, d[:6]])
        d = np.median(np.stack([np.roll(ext, i) for i in range(-6, 7)]), 0)[6:-6]   # tira solavancos isolados
        f = Tratador._endireitar(p + nr * d[:, None], c, max(H, W))
        q = np.zeros((H, W), np.uint8)
        if not liso:
            f = Tratador._endireitar(p, c, max(H, W))
        cv2.fillPoly(q, [np.round(f * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
        return Tratador._tirar_filete(lab, q, max(H, W)) if liso else q

    @staticmethod
    def _tirar_filete(lab, q, tam):
        """Tira restos finos de mesa grudados na borda, só onde o livro é bem diferente da mesa."""
        e = max(4, tam // 230)
        k = np.ones((2 * e + 1, 2 * e + 1), np.uint8)
        dentro = (q > 127).astype(np.uint8)
        fora = (cv2.dilate(dentro, k) == 0).astype(np.float32)
        n = 8 * e + 1
        peso = cv2.blur(fora, (n, n))
        dif = np.full(q.shape, 99, np.float32)
        faixa = (dentro > 0) & (cv2.erode(dentro, np.ones((3 * e, 3 * e), np.uint8)) == 0) & (peso > .02)
        if not faixa.any():
            return q
        fundo = cv2.blur(lab * fora[..., None], (n, n)) / np.maximum(peso, 1e-3)[..., None]
        dif[faixa] = np.linalg.norm(lab[faixa] - fundo[faixa], axis=1)
        # quase todo o livro logo adiante precisa contrastar com a mesa; em capa ou lombada clara não mexe
        z = 6 * e
        anel = cv2.erode(dentro, np.ones((2 * e + 1, 2 * e + 1), np.uint8)).astype(np.float32)
        fg = cv2.resize(cv2.resize(fundo.astype(np.float32), None, fx=.125, fy=.125, interpolation=cv2.INTER_AREA), q.shape[::-1])
        bem = ((np.linalg.norm(lab - fg, axis=2) > 28) & (anel > 0)).astype(np.float32)
        parte = cv2.blur(bem, (z, z)) / np.maximum(cv2.blur(anel, (z, z)), .04)
        cand = (faixa & (dif < 9) & (parte > .93) & (cv2.blur(anel, (z, z)) > .08)).astype(np.uint8)
        # só o que está encostado no lado de fora
        junto = np.maximum(cand, 1 - dentro)
        m, r = cv2.connectedComponents(junto, connectivity=4)
        livres = np.unique(r[dentro == 0])
        sai = (cand > 0) & np.isin(r, livres)
        sai = cv2.morphologyEx(sai.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        if not sai.any():
            return q
        nq = np.where(sai > 0, 0, q).astype(np.uint8)
        return np.minimum(nq, cv2.GaussianBlur(cv2.medianBlur(nq, 5), (0, 0), .8)) if sai.sum() > 50 else q

    @staticmethod
    def _endireitar(f, c, tam):
        """Lados retos do livro viram curvas limpas que se encontram em canto vivo.
        Lado rasgado ou solto (não cabe numa curva suave) fica exatamente como foi encontrado."""
        pol = cv2.approxPolyDP(np.round(c).astype(np.int32)[:, None], tam * .009, True)[:, 0].astype(np.float32)
        n = len(pol)
        if n < 4 or n > 24:
            return f
        lados = []
        for i in range(n):
            a, b = pol[i], pol[(i + 1) % n]
            L = float(np.linalg.norm(b - a))
            lados.append(None)
            if L < tam * .045:
                continue
            u = (b - a) / L
            v = np.array([-u[1], u[0]], np.float32)
            t, y = (f - a) @ u, (f - a) @ v
            corte = min(L * .12, tam * .03)
            ok = (t > corte) & (t < L - corte) & (np.abs(y) < tam * .016)
            if ok.sum() < 8:
                continue
            tt, yy = t[ok] / L, y[ok]
            grau = 2 if L > tam * .2 else 1
            w = np.ones_like(tt)
            for _ in range(12):
                k = np.polyfit(tt, yy, grau, w=w)
                r = np.abs(yy - np.polyval(k, tt))
                w = 1 / np.maximum(r, .6)
            if (r < max(2.2, tam / 700)).mean() < .72:
                continue
            lados[-1] = (a, u, v, L, k)

        def ponto(l, t):
            a, u, v, L, k = l
            return a + u * t[:, None] + v * np.polyval(k, t / L)[:, None]

        def cruza(l1, l2):
            a1, u1, v1, L1, k1 = l1
            x1 = ponto(l1, np.array([L1 * .85, L1], np.float32))
            x2 = ponto(l2, np.array([0, l2[3] * .15], np.float32))
            d1, d2 = x1[1] - x1[0], x2[1] - x2[0]
            det = d1[0] * d2[1] - d1[1] * d2[0]
            if abs(det) < .06 * np.linalg.norm(d1) * np.linalg.norm(d2):
                return None
            q = x2[0] - x1[0]
            return x1[0] + d1 * (q[0] * d2[1] - q[1] * d2[0]) / det
        if not any(l is not None for l in lados):
            return f
        # para cada vértice: canto vivo se os dois lados são bons e se cruzam perto dali
        canto = []
        for i in range(n):
            l1, l2 = lados[i - 1], lados[i]
            z = cruza(l1, l2) if l1 is not None and l2 is not None else None
            canto.append(z if z is not None and np.linalg.norm(z - pol[i]) < tam * .012 else None)
        perto = [int(np.argmin(np.linalg.norm(f - q, axis=1))) for q in pol]
        N = len(f)
        volta = 1 if sum(((perto[(i + 1) % n] - perto[i]) % N) for i in range(n)) <= N * 1.5 else -1
        g = f if volta == 1 else f[::-1]
        if volta == -1:
            perto = [N - 1 - q for q in perto]
        out = []
        for i in range(n):
            j = (i + 1) % n
            l = lados[i]
            if canto[i] is not None:
                out.append(canto[i][None])
            if l is None:
                e = (perto[j] - perto[i]) % N
                out.append(g[(perto[i] + np.arange(e + 1)) % N])
                continue
            L = l[3]
            t0 = float((canto[i] - l[0]) @ l[1]) if canto[i] is not None else min(L * .12, tam * .03)
            t1 = float((canto[j] - l[0]) @ l[1]) if canto[j] is not None else L - min(L * .12, tam * .03)
            if canto[i] is None:
                e = [q for q in ((perto[i] + np.arange(N // 2)) % N) if (g[q] - l[0]) @ l[1] < t0][:int(tam * .04)]
                e = e[:next((x for x, q in enumerate(((perto[i] + np.arange(len(e))) % N)) if (g[q] - l[0]) @ l[1] >= t0), len(e))]
                if e:
                    out.append(g[e])
            if t1 > t0:
                out.append(ponto(l, np.linspace(t0, t1, max(3, int((t1 - t0) / 4)), dtype=np.float32)))
            if canto[j] is None:
                e = []
                for x in range(1, int(tam * .04)):
                    q = (perto[j] - x) % N
                    if (g[q] - l[0]) @ l[1] <= t1:
                        break
                    e.append(q)
                if e:
                    out.append(g[e[::-1]])
        return np.concatenate(out).astype(np.float32)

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
    def montar(a, m, sombra):
        ys, xs = np.where(m > 127)
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        util = LADO - 2 * MARGEM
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
        return np.round(out).astype(np.uint8)

    def tratar(self, dados):
        """Devolve (jpeg_bytes, duvidas)."""
        a = abrir(dados)
        m, duvidas = self.mascara(a)
        x, y, w, h = cv2.boundingRect((m > 127).astype(np.uint8))
        cz = cv2.cvtColor(a[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
        cz = cv2.resize(cz, None, fx=900 / max(w, h), fy=900 / max(w, h), interpolation=cv2.INTER_AREA)
        if cv2.Laplacian(cz, cv2.CV_64F).var() < 45:
            duvidas.append("foto pode estar tremida")
        b, aviso = self.cor(a, m)
        if aviso:
            duvidas.append(aviso)
        return salvar(self.montar(b, m, any(d.startswith("capa clara") for d in duvidas))), duvidas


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
