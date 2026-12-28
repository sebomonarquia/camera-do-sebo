"""Leva o ISBN da consulta de preço para o cadastro de livros do SGI.NET e dispara a pesquisa dele.

O SGI é um programa antigo (VB6): os campos são desenhados na janela e não podem ser lidos nem preenchidos por fora.
Por isso aqui se faz o mesmo que uma pessoa com o leitor: na janela de cadastro já aberta, clica no Código de Barras, digita e dá Enter.
Nunca clica em Gravar, Editar ou Apagar, e não mexe em cadastro que já tenha alguma coisa escrita."""
import ctypes
import os
import threading
import time

TITULOS = ("Cadastro de Livro", "Livros")
CONTROLE = "ThunderRT5UserControl"
CAMPO = (52, 42)                                    # meio do Código de Barras, dentro da área dos campos
# por dentro das bordas: código de barras, título, autor, editora, ISBN e assunto
CAMPOS = ((18, 35, 118, 49), (18, 76, 366, 90), (18, 116, 366, 130), (18, 156, 142, 170), (278, 156, 364, 170), (18, 196, 258, 210))
TITULO = CAMPOS[1]
_vez = threading.Lock()


class Parou(Exception):
    """Motivo, em português, para mostrar na página de consulta."""


def escrito(im, caixa):
    """Tem alguma coisa escrita no campo? O cursor piscando (até 3 colunas) não conta."""
    c = im.crop(caixa).convert("L")
    larg, alt = c.size
    d = c.tobytes()
    if sorted(d)[len(d) // 2] < 170:                # campo escuro: selecionado, coberto ou imagem que falhou
        return True
    return sum(min(d[x::larg]) < 140 for x in range(larg)) > 3


def em_branco(im):
    return not any(escrito(im, c) for c in CAMPOS)


def esperar(teste, segundos, passo=.1):
    fim = time.time() + segundos
    while True:
        r = teste()
        if r or time.time() > fim:
            return r
        time.sleep(passo)


def botao_da_barra(w, form, x):
    """Botões do cadastro não têm nome: valem pela posição na barra (Incluir 8, Gravar 212)."""
    barra = [c for c in w.filhos(form) if c[1] == CONTROLE and 700 <= c[4] <= 760 and 30 <= c[5] <= 45]
    if len(barra) == 1:
        for c in w.filhos(form):
            if c[1] == CONTROLE and c[0] != barra[0][0] and abs(c[2] - barra[0][2] - x) <= 3 and 0 <= c[3] - barra[0][3] <= 12 and c[4] < 100:
                return c[0]
    raise Parou("Não reconheci a tela de cadastro do SGI. Ele pode ter mudado de versão.")


def area_dos_campos(w, form):
    a = [c for c in w.filhos(form) if c[1] == CONTROLE and abs(c[4] - 685) <= 6 and abs(c[5] - 505) <= 6]
    if len(a) != 1:
        raise Parou("Não reconheci a tela de cadastro do SGI. Ele pode ter mudado de versão.")
    return a[0]


def cadastro(w, pid):
    f = [j for j in w.janelas(pid) if j[1] == "ThunderRT6FormDC" and j[2] in TITULOS]
    return f[0][0] if f else None


def avisos(w, pid):
    return [j for j in w.janelas(pid) if j[1] == "#32770"]


def abrir(isbn, w=None):
    """Devolve o texto do que aconteceu. Levanta Parou quando não deu, sem ter mexido no que estava aberto."""
    if w is None:
        if os.name != "nt":
            raise Parou("O SGI só funciona no Windows.")
        w = Windows()
    if not _vez.acquire(blocking=False):
        raise Parou("Ainda estou colocando o livro anterior no SGI.")
    try:
        return _abrir(isbn, w)
    finally:
        _vez.release()


def _abrir(isbn, w):
    principal, pid = w.principal()
    if not principal:
        raise Parou("O SGI está fechado. Abra o SGI e bipe de novo.")
    if avisos(w, pid):
        raise Parou("O SGI está com um aviso aberto. Responda o aviso e bipe de novo.")
    form = cadastro(w, pid)
    if not form:
        raise Parou("O cadastro de livro está fechado no SGI. Clique em Incluir e bipe de novo.")
    w.restaurar(form)
    incluir = botao_da_barra(w, form, 8)
    if w.ligada(incluir):                           # Incluir aceso: livro já gravado na tela, nada a perder
        w.clicar(incluir, 30, 12)
        if not esperar(lambda: not w.ligada(incluir), 4):
            raise Parou("O SGI não abriu um cadastro novo. Clique em Incluir e bipe de novo.")
        time.sleep(.4)
    area = area_dos_campos(w, form)
    if not em_branco(w.foto(form, area)):
        w.trazer(form)
        raise Parou("O SGI está com um cadastro aberto sem gravar. Grave ou feche, e bipe de novo.")
    if not w.trazer(form):
        raise Parou("O Windows não deixou trazer o SGI para a frente. Clique no SGI e bipe de novo.")
    w.clicar(area[0], *CAMPO)
    time.sleep(.15)
    for t in isbn + "\r":
        if w.frente() != form:
            raise Parou("Outra janela entrou na frente do SGI. Confira o Código de Barras e bipe de novo.")
        w.tecla(0x0D if t == "\r" else ord(t))
        time.sleep(.025)
    return _responder(w, pid, form, area)


def _responder(w, pid, form, area):
    """O SGI pergunta se quer usar os dados encontrados. Só esta pergunta é respondida; qualquer outra fica para a pessoa."""
    a = esperar(lambda: avisos(w, pid), 6)
    if not a:
        return "O ISBN está no SGI, mas ele não trouxe dados deste livro."
    sim = [c[0] for c in w.filhos(a[0][0]) if c[1] == "Button" and w.texto(c[0]).replace("&", "") == "Sim"]
    if a[0][2] != "Cadastro encontrado" or len(sim) != 1:
        return "O SGI fez uma pergunta. Veja a tela do SGI."
    w.apertar(sim[0])
    fim = time.time() + 15
    while time.time() < fim:
        time.sleep(.3)
        outros = [j for j in avisos(w, pid) if j[0] != a[0][0]]
        if outros:
            return "O SGI fez outra pergunta. Veja a tela do SGI."
        if w.responde(form) and not avisos(w, pid) and escrito(w.foto(form, area), TITULO):
            return "Livro preenchido no SGI. Confira, ponha o preço e grave."
    return "O ISBN está no SGI. Confira se os dados apareceram."


class Windows:
    """O pouco do Windows que é preciso, com os tipos certos para 64 bits."""

    def __init__(self):
        from ctypes import wintypes as t
        self.t, self.u, self.g = t, ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        self.k = ctypes.WinDLL("kernel32")
        self.CADA = ctypes.WINFUNCTYPE(t.BOOL, t.HWND, t.LPARAM)
        H, P, I, U = t.HWND, ctypes.c_void_p, ctypes.c_int, t.UINT
        u, g = self.u, self.g
        for f, res, args in (
                (u.EnumWindows, t.BOOL, (self.CADA, t.LPARAM)), (u.EnumChildWindows, t.BOOL, (H, self.CADA, t.LPARAM)),
                (u.GetClassNameW, I, (H, t.LPWSTR, I)), (u.GetWindowTextW, I, (H, t.LPWSTR, I)),
                (u.GetWindowThreadProcessId, t.DWORD, (H, P)), (u.GetWindowRect, t.BOOL, (H, P)), (u.IsWindowVisible, t.BOOL, (H,)),
                (u.IsWindowEnabled, t.BOOL, (H,)), (u.IsIconic, t.BOOL, (H,)), (u.ShowWindow, t.BOOL, (H, I)),
                (u.PostMessageW, t.BOOL, (H, U, t.WPARAM, t.LPARAM)), (u.GetForegroundWindow, H, ()), (u.SetForegroundWindow, t.BOOL, (H,)),
                (u.BringWindowToTop, t.BOOL, (H,)), (u.AttachThreadInput, t.BOOL, (t.DWORD, t.DWORD, t.BOOL)),
                (u.SendMessageTimeoutW, P, (H, U, t.WPARAM, t.LPARAM, U, U, P)), (u.keybd_event, None, (t.BYTE, t.BYTE, t.DWORD, P)),
                (u.MapVirtualKeyW, U, (U, U)), (u.PrintWindow, t.BOOL, (H, P, U)), (u.GetDC, P, (H,)), (u.ReleaseDC, I, (H, P)),
                (g.CreateCompatibleDC, P, (P,)), (g.CreateCompatibleBitmap, P, (P, I, I)), (g.SelectObject, P, (P, P)),
                (g.GetDIBits, I, (P, P, U, U, P, P, U)), (g.DeleteObject, t.BOOL, (P,)), (g.DeleteDC, t.BOOL, (P,))):
            f.restype, f.argtypes = res, args

    def texto(self, h, classe=False):
        b = ctypes.create_unicode_buffer(256)
        (self.u.GetClassNameW if classe else self.u.GetWindowTextW)(h, b, 256)
        return b.value

    def retangulo(self, h):
        r = self.t.RECT()
        self.u.GetWindowRect(h, ctypes.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def pid(self, h):
        d = self.t.DWORD()
        self.u.GetWindowThreadProcessId(h, ctypes.byref(d))
        return d.value

    def _lista(self, chamar):
        r = []
        cada = self.CADA(lambda h, _: r.append(h) or True)
        chamar(cada)
        return [h for h in r if self.u.IsWindowVisible(h)]

    def janelas(self, pid=None):
        """(hwnd, classe, título) das janelas visíveis do processo."""
        return [(h, self.texto(h, True), self.texto(h)) for h in self._lista(lambda c: self.u.EnumWindows(c, 0)) if pid is None or self.pid(h) == pid]

    def filhos(self, pai):
        """(hwnd, classe, x, y, largura, altura), com posição de tela."""
        return [(h, self.texto(h, True), *self.retangulo(h)) for h in self._lista(lambda c: self.u.EnumChildWindows(pai, c, 0))]

    def principal(self):
        for h, classe, titulo in self.janelas():
            if classe == "ThunderRT6MDIForm" and titulo.startswith("SGI.NET"):
                return h, self.pid(h)
        return None, 0

    def ligada(self, h):
        return bool(self.u.IsWindowEnabled(h))

    def restaurar(self, h):
        if self.u.IsIconic(h):
            self.u.ShowWindow(h, 9)
            time.sleep(.4)

    def frente(self):
        return self.u.GetForegroundWindow()

    def responde(self, h):
        return bool(self.u.SendMessageTimeoutW(h, 0, 0, 0, 2, 500, None))

    def clicar(self, h, x, y):
        p = y << 16 | x
        self.u.PostMessageW(h, 0x201, 1, p)
        self.u.PostMessageW(h, 0x202, 0, p)

    def apertar(self, botao):
        self.u.PostMessageW(botao, 0xF5, 0, 0)

    def tecla(self, vk):
        s = self.u.MapVirtualKeyW(vk, 0)
        self.u.keybd_event(vk, s, 0, None)
        self.u.keybd_event(vk, s, 2, None)

    def trazer(self, h):
        """O Windows costuma negar a frente a quem roda escondido; tenta do jeito simples ao mais insistente."""
        self.restaurar(h)
        eu = self.k.GetCurrentThreadId()
        for jeito in range(3):
            outra = 0
            if jeito == 1:
                outra = self.u.GetWindowThreadProcessId(self.frente(), None)
                if outra and outra != eu:
                    self.u.AttachThreadInput(eu, outra, True)
            elif jeito == 2:                        # tecla sem função: conta como uso do teclado e libera a troca
                self.u.keybd_event(0xE8, 0, 0, None)
                self.u.keybd_event(0xE8, 0, 2, None)
            self.u.BringWindowToTop(h)
            self.u.SetForegroundWindow(h)
            if outra and outra != eu:
                self.u.AttachThreadInput(eu, outra, False)
            if esperar(lambda: self.frente() == h, .5, .05):
                time.sleep(.15)
                return True
        return False

    def foto(self, form, area):
        """Imagem só da área dos campos, mesmo com outra janela por cima."""
        from PIL import Image
        fx, fy, larg, alt = self.retangulo(form)
        dc = self.u.GetDC(None)
        mem, bmp = self.g.CreateCompatibleDC(dc), self.g.CreateCompatibleBitmap(dc, larg, alt)
        velho = self.g.SelectObject(mem, bmp)
        try:
            ok = self.u.PrintWindow(form, mem, 2)
            self.g.SelectObject(mem, velho)
            cab = (ctypes.c_uint32 * 10)(40, larg, (-alt) & 0xFFFFFFFF, 1 | 32 << 16)
            dados = ctypes.create_string_buffer(larg * alt * 4)
            if not ok or not self.g.GetDIBits(mem, bmp, 0, alt, dados, cab, 0):
                raise Parou("Não consegui ler a tela do SGI. Bipe de novo.")
        finally:
            self.g.DeleteObject(bmp)
            self.g.DeleteDC(mem)
            self.u.ReleaseDC(None, dc)
        x, y = area[2] - fx, area[3] - fy
        return Image.frombuffer("RGB", (larg, alt), dados.raw, "raw", "BGRX", 0, 1).crop((x, y, x + area[4], y + area[5]))
