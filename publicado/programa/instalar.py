"""Cria atalhos, liga junto com o Windows e libera a rede. Chamado pelo INSTALAR.bat."""
import os
import subprocess
import sys

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYW = os.path.join(APP, "python", "pythonw.exe")
PROG = os.path.join(APP, "iniciar.py")
FOTOS = os.path.join(os.path.expanduser("~"), "Fotos do Sebo")
OCULTO = 0x08000000


def ps(cmd, **amb):
    """PowerShell com os caminhos em variáveis de ambiente: acento e espaço não quebram."""
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd],
                       env={**os.environ, **amb}, capture_output=True, creationflags=OCULTO)
    return r.returncode == 0


ATALHO = """$ErrorActionPreference='Stop'; $w=New-Object -ComObject WScript.Shell
function At($onde,$nome,$alvo,$arg,$ic){$a=$w.CreateShortcut((Join-Path $onde ($nome+'.lnk')));$a.TargetPath=$alvo;$a.Arguments=$arg;if($ic){$a.IconLocation=$ic};$a.Save()}
$q=[char]34; $d=[Environment]::GetFolderPath('Desktop'); $s=[Environment]::GetFolderPath('Startup'); $m=[Environment]::GetFolderPath('Programs')
At $d 'Camera do Sebo' $env:S_PYW ($q+$env:S_PROG+$q) $env:S_ICO
At $m 'Camera do Sebo' $env:S_PYW ($q+$env:S_PROG+$q) $env:S_ICO
At $s 'Camera do Sebo' $env:S_PYW ($q+$env:S_PROG+$q+' --quieto') $env:S_ICO
At $d 'Fotos prontas' $env:S_PRONTAS '' ''"""

# apaga regra antiga deste programa (inclusive um bloqueio criado se alguém clicou em Cancelar) e libera só a rede local
REDE = """$ErrorActionPreference='Stop'; $q=[char]34; $c='netsh advfirewall firewall delete rule name=all program='+$q+$env:S_PYW+$q
$b=' & netsh advfirewall firewall add rule name='+$q+'Camera do Sebo'+$q+' dir=in action=allow profile=any remoteip=localsubnet program='+$q+$env:S_PYW+$q
$p=Start-Process cmd -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList ('/c '+$q+$c+$b+' protocol=TCP localport=8790'+$b+' protocol=UDP localport=8791'+$q); exit $p.ExitCode"""
TIRAR = """$q=[char]34; Start-Process cmd -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList ('/c '+$q+'netsh advfirewall firewall delete rule name=all program='+$q+$env:S_PYW+$q+$q)
$n=[Environment]; foreach($o in 'Desktop','Startup','Programs'){Remove-Item (Join-Path $n::GetFolderPath($o) 'Camera do Sebo.lnk') -ErrorAction SilentlyContinue}
Remove-Item (Join-Path $n::GetFolderPath('Desktop') 'Fotos prontas.lnk') -ErrorAction SilentlyContinue"""


def main():
    amb = {"S_PYW": PYW, "S_PROG": PROG, "S_ICO": os.path.join(APP, "programa", "icone.ico"), "S_PRONTAS": os.path.join(FOTOS, "Fotos prontas")}
    if "--tirar" in sys.argv:
        ps(TIRAR, **amb)
        return
    os.makedirs(amb["S_PRONTAS"], exist_ok=True)
    print("  Criando os atalhos...")
    if not ps(ATALHO, **amb):
        print("  Aviso: os atalhos nao foram criados. Abra pela pasta:\n  " + APP)
    print("  Liberando a rede. O Windows vai pedir permissao: clique em SIM.")
    if not ps(REDE, **amb):
        print("  Aviso: a rede nao foi liberada. Sem isso o celular nao acha o PC.\n  Rode o INSTALAR de novo e clique em SIM.")
        input("  Aperte Enter para continuar.")
    print("  Abrindo o programa...")
    subprocess.Popen([PYW, PROG], creationflags=0x00000008 | 0x00000200, close_fds=True, cwd=APP)


if __name__ == "__main__":
    main()
