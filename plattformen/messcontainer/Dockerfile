# Mess-Image (S-739, Entscheidung 088, F-213:k2): Linux, festes Python, feste Prüfumgebung, fester Messausführer.
# Gebaut nur von einem Menschen im eigenen Terminal (Netz nötig): `python3 plattformen/messcontainer/bauen.py` (Außenschritt).
# Die Basis steht mit Digest in beiden FROM-Zeilen (S-1484, Digest des Mehr-Architektur-Index). bauen.py verlangt dieselbe Basis als Argument und verweigert
# jede andere; wer die Basis wechselt, ändert beide Zeilen. Die Pakete kommen aus model/pruefumgebung.txt,
# installiert wie die Prüfumgebung: --require-hashes --no-deps --only-binary=:all:.
# S-788 (Entscheidung 096): git 2.53.0 wie auf dem Mac, aus dem Quellarchiv mit fester Prüfsumme. Bau-Werkzeuge bleiben in dieser Stufe.
FROM python:3.14-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS gitbau
# SHA-256 von git-2.53.0.tar.xz laut https://mirrors.edge.kernel.org/pub/software/scm/git/sha256sums.asc; leer bricht der Bau ab.
ARG GIT_SHA256=5818bd7d80b061bbbdfec8a433d609dc8818a05991f731ffc4a561e2ca18c653
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl xz-utils make gcc libc6-dev zlib1g-dev
RUN curl -fsSL -o /tmp/git.tar.xz https://mirrors.edge.kernel.org/pub/software/scm/git/git-2.53.0.tar.xz \
 && echo "${GIT_SHA256}  /tmp/git.tar.xz" | sha256sum -c - \
 && tar -xJf /tmp/git.tar.xz -C /tmp \
 && make -C /tmp/git-2.53.0 -j"$(nproc)" prefix=/usr sysconfdir=/etc DESTDIR=/aus INSTALL_SYMLINKS=1 \
      NO_CURL=1 NO_EXPAT=1 NO_OPENSSL=1 NO_PERL=1 NO_PYTHON=1 NO_TCLTK=1 NO_GETTEXT=1 NO_RUST=1 all install

# S-773 (Entscheidung 093): git, weil Plattform- und Bootstrap-Tests Repos anlegen.
FROM python:3.14-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604
# O169 (OPL-169, ML-3205): procps für ps (dazu pgrep, pkill, kill); python:3.14-slim bringt es nicht mit, Tests und Plattform rufen ps im Container auf.
# Feste Version für die Debian-Basis des Python-Digests (python:3.14-slim = Debian 13 „trixie“): procps 2:4.0.4-9 laut https://packages.debian.org/trixie/procps
# (Quelle: Debian-Paketarchiv, Suite trixie). Passt die Version nicht zur Basis, bricht apt-get den Bau ab; dann gilt die Version, die
# `apt-cache policy procps` in der Basis nennt (Außenschritt des Architekten beim Bau auf MR1 und MR2).
RUN apt-get update \
 && apt-get install -y --no-install-recommends procps=2:4.0.4-9 \
 && rm -rf /var/lib/apt/lists/*
RUN test -x /usr/bin/ps
COPY --from=gitbau /aus/usr/ /usr/
RUN test "$(git --version)" = "git version 2.53.0"
COPY pruefumgebung.txt /tmp/pruefumgebung.txt
RUN python3 -m venv /opt/pruefumgebung \
 && /opt/pruefumgebung/bin/python3 -m pip install --no-input --require-hashes --no-deps --only-binary=:all: -r /tmp/pruefumgebung.txt \
 && rm /tmp/pruefumgebung.txt
COPY messausfuehrer.py /opt/messausfuehrer.py
# S-795 (F-214:k1): die feste Isolationsprobe, vom Messausführer in jedem Lauf vor dem Prüfbefehl ausgeführt.
COPY isolationsprobe.py /opt/isolationsprobe.py
RUN chmod 0444 /opt/messausfuehrer.py /opt/isolationsprobe.py
ENTRYPOINT ["/opt/pruefumgebung/bin/python3", "/opt/messausfuehrer.py"]
