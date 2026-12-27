"""RS-12 (F-212, Inhalt S-736; Z-38 A-k16): Spur an Story-Übergängen. Jede Schreibstelle von `eintraege.status` einer Story aus RS-12 (statuslint.json, Ebene
story, ohne Anlage und ohne nach zurueck oder abgenommen; die übrigen baut RS-13) schreibt in ihrer Transaktion je Story eine Kettenzeile `story.uebergang`
mit Trace-ID und Code, nach dem UPDATE und vor dem Commit.
RS-13 (F-212): ebenso die Stellen nach zurueck und abgenommen (Ebene story): `backlog._abnehmen` (Code abnehmen), `backlog.extern_abnehmen_mensch`
(extern_abnehmen, nur die Begleitzeile), und die registrierten Helfer `backlog.rueckgabe_buchen` und `prueflauf._zurueckgeben` (zurueckgeben), über die
zurueckgeben, _infra_nachtrag, fachreview_abgeben, prueflauf.ausfuehren, zaehlung.nach_prueflauf, integration.zurueckgeben, integration._nicht_eingearbeitet
und takt._integration_zurueck gehen. Dort steht der Aufruf direkt nach dem UPDATE, vor jeder weiteren Zeile; `rueckgaben.art` bleibt die Art, nicht der Code.

- Trace-ID: ohne Angabe der erste nicht leere Wert aus (a) `eintraege.spur` der Story, (b) der jüngsten `nachrichten.trace_id` mit Vorgang = Story,
  (c) `TR-<Story-ID>`. Eine ausdrücklich leere oder nur aus Leerraum bestehende Trace-ID verweigert `trace_id_fehlt` wie `bus._spur`, bevor etwas
  geschrieben ist. Kein öffentliches Verb nimmt eine Trace-ID entgegen.
- Code: das `ereignis` der Zeile in uebergaenge.json (story) mit diesem von und nach, deren `quelle` die schreibende Funktion nennt; gibt es mehrere, nennt
  die Stelle das Ereignis selbst (ziehen gegenüber ziehen_nach_claim_ablauf). Zur Laufzeit prüft ihn niemand und es gibt keine neue Weigerung; geprüft wird
  er im Test (`ereignisse`).
- antwort_auf: `eintraege.spur_seq` der Story vor diesem Übergang als Text, leer nur beim ersten Übergang. So liest kein Übergang die Kette.
- Danach `eintraege.spur` und `spur_seq` (Migration 250_story_spur). Die Felder stehen in `daten`; die Kettenfassung bleibt 2, die Art steht nicht in
  `kettenfelder.HANDLUNGEN`.
Lesen: `./firma trace <S-n oder TR-…>` (`cli.trace`). Die erste Nachricht eines Vorgangs ohne Nachricht nimmt die Spur der Story (`bus._spur`).
Checked by: plattformen/tests/test_rs13_spur_rueckgabe_abnahme.py."""
import kern
import uebergaenge

TRACE_FEHLT = "trace_id_fehlt"


def ereignisse(von, nach):
    """Die Ereignisse der Story-Tabelle für von → nach, auch ereignisgebundene Zeilen. Nur lesend, für die Prüfung des Codes im Test."""
    return {z["ereignis"] for z in uebergaenge.zeilen("story", alle=True) if z["von"] == von and z["nach"] == nach}


def trace_bestimmen(db, story, trace_id=None):
    """Die Trace-ID des Übergangs nach der Regel oben. Verweigert `trace_id_fehlt` bei einer ausdrücklich leeren Angabe. Liest nur."""
    if trace_id is not None:
        if not (isinstance(trace_id, str) and trace_id.strip()):
            raise kern.Verweigert(TRACE_FEHLT, vorgang=story)
        return trace_id
    zeile = db.execute("SELECT spur FROM eintraege WHERE id = ?", (story,)).fetchone()
    if zeile is not None and (zeile["spur"] or "").strip():
        return zeile["spur"]
    for nachricht in db.execute("SELECT trace_id FROM nachrichten WHERE vorgang = ? ORDER BY rowid DESC", (story,)):
        if (nachricht["trace_id"] or "").strip():
            return nachricht["trace_id"]
    return "TR-" + story


def uebergang(db, story, von, nach, code, trace_id=None):
    """Schreibt die Kettenzeile `story.uebergang` des Übergangs von → nach mit `code` und setzt `spur` und `spur_seq` der Story, in der offenen Transaktion
    `db` der Schreibstelle. Liefert den Eintrag der Kette."""
    spur = trace_bestimmen(db, story, trace_id)
    zeile = db.execute("SELECT spur_seq FROM eintraege WHERE id = ?", (story,)).fetchone()
    antwort_auf = str(zeile["spur_seq"]) if zeile is not None and zeile["spur_seq"] else ""
    eintrag = kern.nachweis("story.uebergang", {"id": story, "von": von, "nach": nach, "code": code, "trace_id": spur, "antwort_auf": antwort_auf}, db=db)
    db.execute("UPDATE eintraege SET spur = ?, spur_seq = ? WHERE id = ?", (spur, eintrag["seq"], story))
    return eintrag
