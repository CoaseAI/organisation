"""S-1554 (F-329): die eine Stelle hinaus. Hier steht nur die Sperre: Ohne den Schalter `versand` verweigert sie `anfrage_versand_aus`, mit ihm
`antwort_tor_fehlt`, solange das Freigabe-Tor (Entwurf, Prüfsumme, Freigabe des Gründers) nicht gebaut ist. Es geht also nichts hinaus, auch nicht bei
eingeschaltetem Schalter. Entscheidung: internes Dokument. Checked by: tests/test_anfrage_schalter.py."""
import anfrage_schalter
import kern


def senden(kanal, antwort, versenden):
    """Ruft `versenden` heute nie. Wer das Freigabe-Tor baut, ersetzt die letzte Weigerung durch die Prüfung der Freigabe."""
    anfrage_schalter.pruefen("versand")
    raise kern.Verweigert("antwort_tor_fehlt", kanal=kanal)
