# ADR-0003: Eigene Identität je Firmenagent
Datum: 2026-09-10 · Status: akzeptiert
## Kontext
Agenten, die unter Gruenders Konten arbeiten, machen Zugriffe unnachvollziehbar und Freigaben wirkungslos (Autor = Reviewer).
## Entscheidung
Je Agent ein eigenes Konto mit Mindestrechten: GitHub-Maschinenkonto `coase-agents` (PR ohne Merge), CRM-Rolle Agent, Bank nur lesend,
Buchhaltung Rolle Erfasser, Support-Postfach nur Entwurf, AWS-Rollen je Technik-Agent. Zahlungen und Versand nach außen immer manuell durch Gruender.
## Konsequenzen
Mehr Konten zu verwalten (`internes Dokument`), dafür Audit je Agent und ein echtes Vier-Augen-Prinzip.
