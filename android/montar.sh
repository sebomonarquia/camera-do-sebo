#!/bin/bash
# monta e assina o APK. A chave em chaves/chave.jks precisa ser guardada: sem ela, atualizar exige desinstalar.
set -e; cd "$(dirname "$0")"; export JAVA_TOOL_OPTIONS= _JAVA_OPTIONS=
P=/usr/lib/android-sdk/platforms/android-23/android.jar; rm -rf bin; mkdir -p bin/cls bin/gen
aapt package -f -m -J bin/gen -M AndroidManifest.xml -S res -I $P -F bin/a.apk
javac -nowarn -Xlint:-options -encoding UTF-8 -source 8 -target 8 -bootclasspath $P -d bin/cls $(find src bin/gen -name '*.java')
dalvik-exchange --dex --min-sdk-version=24 --output=bin/classes.dex bin/cls
(cd bin && aapt add a.apk classes.dex >/dev/null); zipalign -f -p 4 bin/a.apk bin/b.apk
[ -f ../chaves/chave.jks ] || keytool -genkeypair -keystore ../chaves/chave.jks -storepass "$(cat ../chaves/senha.txt)" -keypass "$(cat ../chaves/senha.txt)" -alias sebo -keyalg RSA -keysize 2048 -validity 12000 -dname "CN=Sebo Monarquia" 2>/dev/null
apksigner sign --ks ../chaves/chave.jks --ks-pass file:../chaves/senha.txt --out ../programa/camera-do-sebo.apk bin/b.apk; rm -f ../programa/*.idsig
apksigner verify -v ../programa/camera-do-sebo.apk | head -5; aapt dump badging ../programa/camera-do-sebo.apk | grep -E 'package|sdk|target|launch|label'
N=$(aapt dump badging ../programa/camera-do-sebo.apk | sed -n "s/.*versionCode='\([0-9]*\)' versionName='\([0-9.]*\)'.*/{\"n\": \1, \"versao\": \"\2\"}/p"); echo "$N" > ../programa/apk.json
