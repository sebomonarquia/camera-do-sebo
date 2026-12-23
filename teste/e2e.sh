cd /home/claude/sebo; export SEBO_FOTOS="/tmp/João/Fotos do Sebo" SEBO_DADOS=/tmp/João/dados; rm -rf /tmp/João; mkdir -p /tmp/João; pkill -f programa.py; sleep 1
(python3 programa/programa.py --quieto >/tmp/prog.log 2>&1 &); sleep 4; D=$(date +%F)
C=$(curl -s localhost:8790/dados | python3 -c "import json,sys;print(json.load(sys.stdin)['codigo'])")
export JAVA_TOOL_OPTIONS= _JAVA_OPTIONS=; mkdir -p teste/bin; javac -d teste/bin android/src/br/monarquia/camera/Rede.java teste/TesteRede.java 2>&1 | grep -i error; java -cp teste/bin TesteRede $C $D 2>&1 | grep -v Picked
find /tmp/João/Fotos* | sort; cat /tmp/João/dados/registro.txt; cat /tmp/prog.log
