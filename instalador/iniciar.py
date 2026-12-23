"""Liga o programa, troca a versão quando há uma nova pronta e volta para a anterior se ela não funcionar.
Este arquivo não é atualizado pela internet: por isso é pequeno e só faz isto."""
import http.client
import json
import os
import shutil
import subprocess
import sys
import time

APP = os.path.dirname(os.path.abspath(__file__))
P, N, V, R = (os.path.join(APP, x) for x in ("programa", "programa_nova", "programa_anterior", "programa_ruim"))
INTERNO = os.environ.get("SEBO_DADOS") or os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Camera do Sebo", "dados")


def mover(a, b):
    for i in range(30):                 # antivírus pode segurar a pasta por alguns segundos
        try:
            os.rename(a, b)
            return True
        except OSError:
            time.sleep(.5)
    return False


def numero(pasta):
    try:
        with open(os.path.join(pasta, "versao.json"), encoding="utf-8") as f:
            return json.load(f)["n"]
    except (OSError, ValueError, KeyError):
        return 0


def trocar():
    """Põe a versão nova no lugar. Se a luz cair no meio, a próxima abertura termina ou desfaz."""
    if not os.path.isdir(P) and os.path.isdir(V):
        mover(V, P)
    if not os.path.exists(os.path.join(N, "pronta.ok")) or not os.path.exists(os.path.join(N, "programa.py")):
        return False
    shutil.rmtree(V, ignore_errors=True)
    if os.path.isdir(V) or not mover(P, V):
        return False
    if not mover(N, P):
        mover(V, P)
        return False
    return True


def pergunta():
    try:
        c = http.client.HTTPConnection("127.0.0.1", 8790, timeout=3)
        c.request("GET", "/celular/saude")
        return json.loads(c.getresponse().read())
    except (OSError, ValueError, http.client.HTTPException):
        return {}


def saudavel(filho, n):
    fim = time.time() + 90
    while time.time() < fim and filho.poll() is None:
        s = pergunta()
        if s.get("pronto") and s.get("n") == n:
            return True
        time.sleep(1)
    return False


def desfazer(filho, n):
    filho.kill()
    filho.wait()
    time.sleep(1)
    arq = os.path.join(INTERNO, "versoes_ruins.json")
    try:
        with open(arq, encoding="utf-8") as f:
            ruins = json.load(f)
    except (OSError, ValueError):
        ruins = []
    with open(arq, "w", encoding="utf-8") as f:
        json.dump(sorted(set(ruins) | {n}), f)
    shutil.rmtree(R, ignore_errors=True)
    if mover(P, R):
        mover(V, P)


def main():
    args, quedas = sys.argv[1:], []
    while True:
        nova = False if pergunta() else trocar()
        filho = subprocess.Popen([sys.executable, os.path.join(P, "programa.py"), *args], cwd=APP)
        args = ["--quieto"]
        if nova and not saudavel(filho, numero(P)):
            if filho.poll() == 0:       # foi fechado de propósito: não é defeito da versão
                return
            if filho.poll() is not None:
                filho = subprocess.Popen([sys.executable, os.path.join(P, "programa.py"), *args], cwd=APP)
            if filho.poll() is not None or not saudavel(filho, numero(P)):
                if filho.poll() == 0:
                    return
                desfazer(filho, numero(P))
                continue
        cod = filho.wait()
        if cod == 0:
            return
        if cod != 75:                   # 75 = reiniciar para atualizar; outro = caiu
            quedas = [t for t in quedas if time.time() - t < 600] + [time.time()]
            if len(quedas) > 5:
                return
            time.sleep(3)


if __name__ == "__main__":
    main()
