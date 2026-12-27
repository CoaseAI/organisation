"""S-594 (Z-40 k5, R-36): packt ein Archiv (tar, auch gzip, bzip2 oder xz, und zip) im Speicher aus. Rein: ohne Datei, ohne Uhr, ohne Datenbank. Gleiche Bytes geben
die gleiche, nach Pfad sortierte Liste. Nur reguläre Dateien unter relativen Pfaden; alles andere verweigert das ganze Archiv. Rechtebits und Zeiten gelten nicht.
Checked by: tests/test_c_k5_laufzeit.py."""
import bz2
import gzip
import io
import lzma
import re
import stat
import tarfile
import zipfile
import zlib

import kern

EINTRAEGE_MAX = 10000  # nur gegen ein Archiv aus lauter leeren Einträgen; die Grenze ist die Summe der Bytes
# Die vollen Signaturen, denn ein tar beginnt mit dem Namen seines ersten Eintrags (PKG-INFO, BZhinweise.txt). bzip2: Blockgröße und Blockkopf oder leerer Strom.
PACKER = ((rb"\x1f\x8b\x08", gzip.open), (rb"BZh[1-9](?:1AY&SY|\x17rE8P\x90)", bz2.BZ2File), (rb"\xfd7zXZ\x00", lzma.LZMAFile))
ZIP = rb"PK(?:\x03\x04|\x05\x06)"


def _pfad(name):
    """Der Pfad eines Eintrags als Teile, [] für die Wurzel. Absolut, mit `..`, Rückstrich, Doppelpunkt oder `.git` ist ein Ausbruch."""
    while name.startswith("./"):
        name = name[2:]
    name = name[:-1] if name.endswith("/") else name
    if name in ("", "."):
        return []
    teile = name.split("/")
    if any(t in ("", ".", "..") or t != t.strip() or t.casefold() == ".git" or any(z in t for z in "\\:\0") for t in teile):
        raise kern.Verweigert("archiv_pfad_ausbruch")
    return teile


def _tar(roh):
    with tarfile.open(fileobj=io.BytesIO(roh), mode="r:") as t:
        for info in t:
            if not (info.isdir() or info.isreg()) or info.issparse():
                raise kern.Verweigert("archiv_eintrag_unzulaessig", erlaubt="reguläre Dateien und Ordner")
            yield info.name, info.isdir(), (lambda n, i=info: t.extractfile(i).read(n)), info.size
        if roh[t.offset:].strip(b"\0"):  # ein beschädigter Kopf beendet die Liste still
            raise kern.Verweigert("archiv_ungueltig")


def _zip(roh):
    with zipfile.ZipFile(io.BytesIO(roh)) as z:
        for info in z.infolist():
            art = stat.S_IFMT(info.external_attr >> 16)
            if info.flag_bits & 1 or art not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise kern.Verweigert("archiv_eintrag_unzulaessig", erlaubt="reguläre Dateien und Ordner, unverschlüsselt")

            def lesen(n, i=info):
                with z.open(i) as datei:
                    return datei.read(n)
            yield info.orig_filename, info.orig_filename.endswith("/") or art == stat.S_IFDIR, lesen, info.file_size


def auspacken(daten, grenze):
    """[(Pfad mit /, Bytes)], sortiert. `grenze`: höchstens so viele Bytes zusammen. Verweigert archiv_ungueltig, archiv_leer, archiv_zu_gross,
    archiv_pfad_ausbruch, archiv_eintrag_unzulaessig und archiv_pfad_doppelt (auch in anderer Schreibung oder Datei und Ordner zugleich)."""
    dateien, gesehen, ordner, summe, zahl = [], set(), set(), 0, 0
    try:
        packer = next((p for kopf, p in PACKER if re.match(kopf, daten)), None)
        if packer:  # das Entpackte ist begrenzt, auch was zwischen den Dateien steht
            with packer(io.BytesIO(daten)) as strom:
                daten = strom.read(2 * grenze + 1)
            if len(daten) > 2 * grenze:
                raise kern.Verweigert("archiv_zu_gross", hoechstens=grenze)
        for name, ist_ordner, lesen, groesse in (_zip if re.match(ZIP, daten) else _tar)(daten):
            zahl += 1
            teile = _pfad(name)
            if zahl > EINTRAEGE_MAX or summe + (0 if ist_ordner else groesse) > grenze:
                raise kern.Verweigert("archiv_zu_gross", hoechstens=grenze)
            klein = [t.casefold() for t in teile]
            vorn = {"/".join(klein[:n]) for n in range(1, len(klein))}
            if ist_ordner:
                ordner |= vorn | ({"/".join(klein)} if klein else set())
                continue
            if not teile:
                raise kern.Verweigert("archiv_pfad_ausbruch")
            if "/".join(klein) in gesehen:
                raise kern.Verweigert("archiv_pfad_doppelt")
            inhalt = lesen(grenze - summe + 1)
            summe += len(inhalt)
            if summe > grenze:
                raise kern.Verweigert("archiv_zu_gross", hoechstens=grenze)
            gesehen.add("/".join(klein))
            ordner |= vorn
            dateien.append(("/".join(teile), inhalt))
    except kern.Verweigert:
        raise
    except (tarfile.TarError, zipfile.BadZipFile, zlib.error, lzma.LZMAError, EOFError, OSError, ValueError, NotImplementedError, RuntimeError, AttributeError):
        raise kern.Verweigert("archiv_ungueltig", erwartet="tar (auch gz, bz2, xz) oder zip") from None
    if gesehen & ordner:
        raise kern.Verweigert("archiv_pfad_doppelt")
    if not dateien:
        raise kern.Verweigert("archiv_leer")
    return sorted(dateien)
