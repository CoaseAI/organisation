import math
from itertools import product

out=[]
def P(*a): out.append(" ".join(str(x) for x in a))

# ---------- 1. Korrelierte Fehler ----------
P("## 1 Korrelierte Fehler: Erkennungsrate zweier Prüfer")
P("Modell: Einzel-Verfehlquote m je Prüfer; Anteil q der Fehler liegt im gemeinsamen blinden Fleck (dort verfehlen beide).")
P("kombinierte Verfehlquote = q*m + (1-q)*m^2")
P("")
P("| Einzel-d | Konstellation | q | kombiniert d | Gewinn |")
P("|---|---|---|---|---|")
konst=[("gleiches Modell, gleicher Prompt",0.85),("gleiches Modell, anderer Kontextzuschnitt/Aufgabe",0.55),("andere Modellfamilie",0.30),("unabhaengig (theoretisch)",0.0)]
for d in (0.70,0.80,0.90):
    m=1-d
    for name,q in konst:
        mm=q*m+(1-q)*m*m
        P(f"| {d:.2f} | {name} | {q:.2f} | {1-mm:.3f} | +{(1-mm-d)*100:.1f} Pt |")
P("")
P("Deterministische Zweitpruefung: d=1 fuer die spezifizierte Fehlerklasse, 0 sonst; keine Korrelation mit dem Modell.")
P("")

# ---------- 2. Injektionsstatistik ----------
P("## 2 Fehlerinjektion: wie viele Injektionen beweisen eine Erkennungsrate?")
def binom_cdf(k,n,p):
    s=0.0
    for i in range(k+1):
        s+=math.comb(n,i)*p**i*(1-p)**(n-i)
    return s
def lower_bound(k,n,alpha=0.05):
    # Clopper-Pearson one-sided lower bound for success prob given k failures (misses) among n
    # successes = n-k. find largest p such that P(X<=n-k successes) ... simpler: find smallest p with P(misses<=k | miss rate 1-p) >= alpha
    lo,hi=0.0,1.0
    for _ in range(60):
        mid=(lo+hi)/2
        # probability of observing <=k misses if true detection = mid
        pr=binom_cdf(k,n,1-mid)
        if pr>=alpha: hi=mid
        else: lo=mid
    return lo
P("Clopper-Pearson, einseitig, 95 % Sicherheit: kleinste Zahl n Injektionen, bei der k Fehlschläge noch d >= Ziel belegen")
P("")
P("| Ziel d | 0 Fehlschlaege | 1 | 2 | 3 |")
P("|---|---|---|---|---|")
need={}
for target in (0.90,0.95,0.98):
    row=[]
    for k in range(4):
        n=k+1
        while lower_bound(k,n)<target:
            n+=1
            if n>5000: break
        row.append(n); need[(target,k)]=n
    P(f"| {target:.2f} | {row[0]} | {row[1]} | {row[2]} | {row[3]} |")
P("")
P("Zeit bis zum Beweis bei Inline-Injektion (Beispiel: 40 Auftraege/Woche je Linie, Rate 2 %, 6 Fehlerklassen gleich verteilt):")
for target in (0.90,0.98):
    n=need[(target,0)]
    inj_week=40*0.02
    per_class_week=inj_week/6
    P(f"- Ziel {target:.2f}: {n} Injektionen je Klasse ohne Fehlschlag -> {n/per_class_week:.0f} Wochen je Klasse")
P("Folgerung: Inline-Injektion kann Erkennungsraten nur ueberwachen (Drift), nicht beweisen. Beweis durch Offline-Kampagnen: 150 markierte Artefakte je Klasse in einem Lauf.")
P("")
# cost of a campaign
P("Kosten einer Kampagne (Annahmen: 150 Artefakte x 6 Klassen = 900 Pruefungen; Pruefer-Aufruf 12k Input + 1k Output Tokens; Preise s. Abschnitt 4):")
for name,pin,pout in (("Sonnet-Klasse",3,15),("Opus-Klasse",15,75)):
    cost=900*(12000*pin+1000*pout)/1e6
    P(f"- {name}: ca. {cost:.0f} USD je Kampagne")
P("")

# ---------- 3. Entscheidungsmodell je Pruefpunkt ----------
P("## 3 Entscheidungsmodell je Pruefpunkt")
P("Erwarteter Schaden ohne Pruefung: p*S. Mit Pruefung (Erkennung d, Kosten c je Auftrag): p*S*(1-d) + c. Pruefung lohnt, wenn p*S*d > c.")
P("Annahmen: Gruenders Zeit 150 EUR/h = 2,5 EUR/min; probabilistische Pruefung 0,05-0,25 USD je Aufruf (Abschnitt 4); deterministische Pruefung ~0 je Auftrag nach einmaligem Bau (2-8 h Architekt).")
P("")
P("| Fall | p | S (EUR) | p*S | d_det | d_prob | 2. Prob (Familie) | Mensch | Empfehlung |")
P("|---|---|---|---|---|---|---|---|---|")
cases=[
("R0 Formatfehler in interner Notiz",0.20,5,True,0.8,"-","-"),
("R1 Verweis bricht in internem Werkzeug",0.10,120,True,0.85,"-","-"),
("R1 Spec-Abschnitt inkonsistent (nicht spezifizierbar)",0.08,400,False,0.80,0.93,"-"),
("R2 Falsche Aussage in Doku/Website",0.05,1500,False,0.80,0.93,"4 min"),
("R2 Support-Antwort falsch",0.05,800,False,0.85,0.95,"3 min"),
("R3 Kompatibilitaetsbruch im Spec-Release",0.03,15000,True,0.9,0.97,"15 min"),
("R3 Zahlung falsch",0.02,3000,True,"-","-","2 Menschen"),
]
for name,p,S,det,dp,dp2,human in cases:
    ps=p*S
    rec=[]
    if det: rec.append("D (Kosten ~0)")
    cprob=0.12
    if dp!="-":
        gain=ps*dp
        rec.append(f"P lohnt ({gain:.1f} EUR > {cprob} USD)" if gain>cprob else f"P lohnt nicht ({gain:.2f} < {cprob})")
    if dp2!="-":
        gain2=ps*(dp2-dp)
        rec.append(f"2. Familie {'lohnt' if gain2>cprob else 'lohnt kaum'} ({gain2:.2f} EUR)")
    if human!="-":
        rec.append(f"Mensch {human}: Rest p*S*(1-d)=" + (f"{ps*(1-(dp2 if dp2!='-' else (dp if dp!='-' else 0))):.1f} EUR" if dp!="-" else "Vier-Augen-Pflicht"))
    P(f"| {name} | {p} | {S} | {ps:.1f} | {'1 (spez.)' if det else 'nicht spez.'} | {dp} | {dp2} | {human} | {'; '.join(rec)} |")
P("")
P("Regel daraus: D immer, wenn spezifizierbar. P, wenn p*S*d > c (bei c ~0,1 USD fast immer ab p*S > 1 EUR). Zweite Familie nur, wenn p*S*(d2-d1) > c, also ab p*S > ~5 EUR -> R2/R3. Mensch, wenn irreversibel oder Rest p*S*(1-d) > 2,5 EUR je Minute Pruefzeit.")
P("")

# ---------- 4. Mini-Lauf ----------
P("## 4 Mini-Lauf Einheit A und B")
prices={"sonnet":(3,15),"opus":(15,75),"haiku":(1,5)}
def cost(calls,tin,tout,model):
    pi,po=prices[model]
    return calls*(tin*pi+tout*po)/1e6
scen={
 "A Start":dict(orders=40, r=(0.45,0.35,0.15,0.05), prod=("sonnet",30000,4000), prob_reviews={"R0":0,"R1":1,"R2":2,"R3":3}, review=("opus",15000,1500), gruender_min={"R0":0,"R1":2,"R2":4,"R3":15}, tandem_calls_week=20, tandem=("opus",20000,2000), scout=2, coord_cost=0.5),
 "A nach DoR":dict(orders=60, r=(0.45,0.35,0.15,0.05), prod=("sonnet",30000,4000), prob_reviews={"R0":0,"R1":1,"R2":2,"R3":3}, review=("sonnet",15000,1500), gruender_min={"R0":0,"R1":0,"R2":4,"R3":15}, tandem_calls_week=20, tandem=("opus",20000,2000), scout=2, coord_cost=0.5),
 "B Start":dict(orders=50, r=(0.50,0.35,0.12,0.03), prod=("sonnet",40000,6000), prob_reviews={"R0":0,"R1":1,"R2":2,"R3":3}, review=("opus",20000,2000), gruender_min={"R0":0,"R1":3,"R2":5,"R3":20}, tandem_calls_week=25, tandem=("opus",20000,2000), scout=2, coord_cost=0.5),
 "B nach DoR":dict(orders=80, r=(0.50,0.35,0.12,0.03), prod=("sonnet",40000,6000), prob_reviews={"R0":0,"R1":1,"R2":2,"R3":3}, review=("sonnet",20000,2000), gruender_min={"R0":0,"R1":0,"R2":5,"R3":20}, tandem_calls_week=25, tandem=("opus",20000,2000), scout=2, coord_cost=0.5),
}
P("Annahmen: Auftraege je Woche und Verteilung auf R0-R3 frei gewaehlt; Produzentenlauf 1 je Auftrag; probabilistische Reviews je Klasse 0/1/2/3; Start-Reviews auf Opus-Klasse, nach DoR auf Sonnet-Klasse mit deterministischem Anteil; Tandem 20-25 Aufrufe/Woche; Preise USD je 1M Token: Sonnet-Klasse 3/15, Opus-Klasse 15/75 (Listenpreise, Annahme; Subscription ersetzt sie in Phase 0).")
P("")
P("| Szenario | Auftraege/Wo | Produktion USD/Wo | Reviews USD/Wo | Tandem+Scout USD/Wo | Summe USD/Wo | Summe USD/Monat | Gruender min/Wo | Tandem-Anteil an Teamkosten |")
P("|---|---|---|---|---|---|---|---|---|")
for name,s in scen.items():
    o=s["orders"]; cls=["R0","R1","R2","R3"]
    n={c:o*f for c,f in zip(cls,s["r"])}
    prodc=cost(o,*s["prod"][1:],s["prod"][0])
    revcalls=sum(n[c]*s["prob_reviews"][c] for c in cls)
    revc=cost(revcalls,*s["review"][1:],s["review"][0])
    tandc=cost(s["tandem_calls_week"],*s["tandem"][1:],s["tandem"][0])+cost(s["scout"],30000,3000,"sonnet")+s["coord_cost"]
    gruender=sum(n[c]*s["gruender_min"][c] for c in cls)
    tot=prodc+revc+tandc
    P(f"| {name} | {o} | {prodc:.1f} | {revc:.1f} | {tandc:.1f} | {tot:.1f} | {tot*4.33:.0f} | {gruender:.0f} | {tandc/(prodc+revc)*100:.0f} % |")
P("")
P("Gruenders Fixkosten je Woche zusaetzlich: Einheitenbericht lesen 2 x 15 min, Unternehmenstakt 90 min/Monat (~21 min/Wo), Architektur-Sitzung 90 min/Monat (~21 min/Wo), Freigabefenster Stab (bestehend).")
P("")
# Gruender load total
for name in ("Start","nach DoR"):
    a=scen[f"A {name}"]; b=scen[f"B {name}"]
    def gruender(s):
        o=s["orders"]; return sum(o*f*s["gruender_min"][c] for c,f in zip(["R0","R1","R2","R3"],s["r"]))
    tot=gruender(a)+gruender(b)+30+21+21
    P(f"- {name}: Gruender gesamt ca. {tot:.0f} min/Woche = {tot/60:.1f} h (Ziel < 5 h inkl. uebriger Freigaben)")
P("")
P("Lesart: Beim Start liegt Gruender mit zwei Linien bei ~{:.1f} h/Woche allein aus Qualitaetsfreigaben; der Hebel ist R1 ohne Gruender nach DoR (QE2), nicht die Modellkosten.".format((scen['A Start']['orders']*sum(f*scen['A Start']['gruender_min'][c] for c,f in zip(['R0','R1','R2','R3'],scen['A Start']['r']))+scen['B Start']['orders']*sum(f*scen['B Start']['gruender_min'][c] for c,f in zip(['R0','R1','R2','R3'],scen['B Start']['r']))+72)/60))
open("results.md","w").write("\n".join(out))
print("\n".join(out))
