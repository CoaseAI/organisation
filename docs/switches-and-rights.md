# Switches and rights

This page describes how much control you hand to the agents and how much you keep. It has two parts: the **switches**, which turn extra behaviour on or off,
and the **rights table**, which says who may carry out a human decision. An automated test compares both with the code (`internes Dokument`).

The founder is the human who owns the company you run with this platform. "The founder's own terminal" means a shell you use yourself, outside any agent
session or agent run. Command names, switch keys and refusal codes are German identifiers; they are written here exactly as the code uses them.

## How switches work

- A new power is normally delivered switched **off**. While it is off, the platform refuses the related action with a code, or keeps its earlier behaviour.
- A switch counts as on only if its stored state is exactly the "on" value. Missing or unreadable state counts as off, unless a row below says otherwise.
- Turning a switch on takes a reason (`--grund`). Most switches can only be set by the founder in the founder's own terminal, with `--mensch <founder-id>`.
- The column **Shipped** shows the state of a fresh installation.

## Emergency stop

`./firma stop` sets the stop flag and ends running processes. `./firma start` lifts it, only from your own terminal.

## Switches set with `./firma k9 schalten <switch> an|aus`

`./firma k9 liste` shows the current state of all of them.

<!-- switches: k9 -->
| Switch | Shipped | When on |
|---|---|---|
| `story_besetzen` | off | A team product owner may assign the building agent and the specialist reviewer of a story. |
| `fortsetzen_k9` | off | The architect may resume a halted story only with a different target agent or with a new cause that the platform can prove. |
| `geruest_pflicht` | off | In a product built from the scaffold, commits and measurement runs are refused if the branch does not contain the current scaffold. |
| `buendel_schliessen` | off | A team product owner may book one of the team's own stories as done if it is proven to be contained in an accepted bundle story. |
| `buendel_uebernehmen_architekt` | off | The architect may, under the delegation, take over a bundle for the product `organisation` that contains the current main branch (row `E16-21`). |
| `mangel_verschieben` | off | A defect may be moved to another story, with the consent of the unit product owner. |
| `zurueckstellung_vormerken` | off | A unit product owner may mark a criterion for deferral during planning. |
| `eingangsfilter` | off | Text with a security finding is held back before it reaches a model. |
| `zurueckstellung_zuruecknehmen` | off | The founder may take back a deferral that was granted with a plan approval. |
| `stab_nachrichten` | off | The staff agent's interactive session may send messages to agents and list them. |
| `stab_lauf_ohne_rueckfrage` | off | The staff agent's interactive session may start runs and resume stories without asking first. |
| `stab_sitzung_voll` | off | The staff agent's interactive session gets all built-in tools; only the hard blocks remain. Runs are not affected. |
| `tut_rolle_setzen` | off | A unit product owner may set the role of a delivery team member. |
| `eingriff_sperre` | off | A final report is refused if the story changed files it had not announced. |
| `dublettensperre` | off | Creating a feature or story with the same content under the same goal is refused. |
| `ein_lauf_je_agent` | off | The scheduler starts at most one model run per agent at a time. |
| `teilauftrag_anlegen` | off | The product owner of an approved unit may create a sub-order of a story for a registered service provider. |

## Staff agent verbs: `./firma stab schalten <verb> an|aus`

<!-- switches: stab -->
| Switch | Shipped | When on |
|---|---|---|
| `rueckgabe` | off | The staff agent may return a plan to the units before it starts. |
| `epic_anlegen` | off | The staff agent may create an epic under a valid goal. |
| `zweites_auge` | off | The staff agent may complete a four-eyes check as the second role, never at a goal gate. |

On the command line the last two are typed `epic-anlegen` and `zweites-auge`.

## Role separation: `./firma k6 schalten <switch> an|aus`

<!-- switches: k6 -->
| Switch | Shipped | When on |
|---|---|---|
| `epic_e_po` | off | A unit product owner may create and accept epics. |
| `feature_verwerfen_architekt` | off | The architect may discard a feature during replanning, under a standing order. |
| `zweites_auge_rolle` | off | A different agent role may confirm instead of a human release, except at a goal gate. |

`./firma k6 zieltore` sets the list of goal gates. Without a valid list every process and code counts as a goal gate.

## Measurement rights of the architect: `./firma messakteur schalten <right> an|aus`

Each needs the founder's word in the chat when the architect acts on it.

<!-- switches: messakteur -->
| Switch | Shipped | When on |
|---|---|---|
| `standard_messakteur` | off | A goal criterion without a named measurer gets the architect as measurer. |
| `ziel_akteur` | off | The architect may change who measures a goal criterion, never to or from the founder. |
| `kriterium_nachtragen` | off | The architect may link a criterion to an open external measurement step. |
| `zweck_impuls` | off | The architect may rewrite the purpose of an external step that has not started. |

## Tool steps of the architect: `./firma werkzeugschritt schalten <right> an|aus`

The architect acts only inside an external tool step that is in progress, under a standing order.

<!-- switches: werkzeugschritt -->
| Switch | Shipped | When on |
|---|---|---|
| `git_richten` | off | Repair a product repository after an open git operation or a missing main branch, without losing data. |
| `integrieren` | off | Fast-forward an accepted story into the main branch, locally only. |
| `uebernahme` | off | Write the handover package of a goal. |
| `produkt_anlegen` | off | Create a product and set the rules of a product created in the same step. |
| `team_anlegen` | off | Create a team. |
| `agent_anlegen` | off | Hire an agent from the allowed profiles. |
| `pruefumgebung_bauen` | off | Build the test environment. |
| `kriterium_ergebnis` | off | Record the result of a criterion. |

## Go in advance: `./firma planung go-vorab-schalten <switch> an|aus`

<!-- switches: go_vorab -->
| Switch | Shipped | When on |
|---|---|---|
| `go_vorab_bindung` | off | A go in advance is bound to a passed plan review and the plan's checksum. Needs the plan reviewer to be on. |
| `go_vorab_widerruf_architekt` | off | The architect may revoke a go in advance when there is a finding. |
| `go_widerruf_architekt` | off | The architect may revoke a single go when there is a finding. |

## Ticket rights: `./firma ticket einschalten --recht <right>`

Turn off with `./firma ticket ausschalten`.

<!-- switches: ticket -->
| Switch | Shipped | When on |
|---|---|---|
| `beginnen` | off | The assigned worker may start an open ticket. |
| `loesen` | off | The assigned worker may report a solution. |
| `ablehnen` | off | A ticket may be declined with a reason. |
| `wieder_oeffnen` | off | The requesting team's product owner may reopen a solved ticket. |
| `schliessen` | off | The requesting team's product owner may close a solved ticket. |
| `entfallen` | off | An unsolved ticket whose gap no longer exists may be closed with a reason. |

## Further switch commands

All are off when shipped and are set from the founder's own terminal, except where a row says otherwise.

The request function behind `./firma anfrage einschalten` is shipped, switched off and not yet finished, because the fetchers are not built yet; see [playbooks/anfragekanaele-einrichten.md](../playbooks/anfragekanaele-einrichten.md) (in German).

No switch sends a reply on its own: the founder releases each draft in their own terminal, for exactly one text and recipient (`anfrage antwort`, then `anfrage freigeben` with the checksum). A newer draft voids the release.

<!-- switches: commands -->
| Turn on | Turn off | When on |
|---|---|---|
| `./firma story-entsperren einschalten` | `./firma story-entsperren ausschalten` | The architect may unblock a blocked story. |
| `./firma adhoc einschalten` | `./firma adhoc ausschalten` | The owner of an ad hoc task may close it. |
| `./firma adhoc ersetzen-einschalten` | `./firma adhoc ersetzen-ausschalten` | The unit product owner may replace a stuck ad hoc task of their unit (owner archived or never woken) with a new one. Off when shipped, separate from closing and from re-slicing; the tool `adhoc_ersetzen` also has to be on the tool allow list. |
| `./firma anfrage einschalten <eingang\|versand>` | `./firma anfrage ausschalten <eingang\|versand>` | One switch each for requests from outside: `eingang` lets them be accepted, `versand` lets replies reach the send gate. Takes a reason; sends nothing by itself. |
| `./firma konsequenzimpuls einschalten` | `./firma konsequenzimpuls ausschalten` | The unit product owner and agility master may give a consequence impulse; works only together with `konsequenzautomat`. |
| `./firma partner einschalten <Kennung>` | `./firma partner ausschalten <Kennung>` | One switch per partner, addressed only by a neutral identifier `P-<number>`: messages may be accepted and handed out and the partner's core may be started. Takes a reason; sends nothing by itself. |
| `./firma p2 einschalten` | `./firma p2 ausschalten` | Multi-level review of plans started afterwards. `./firma p2 beitraege einschalten` and `./firma p2 impuls einschalten` add the tools for contributions and impulses. |
| `./firma planpruefer einschalten` | `./firma planpruefer ausschalten` | An independent plan reviewer is required. Possible only after a booked, passed probe run; the founder revokes it with `./firma planpruefer probelauf-widerrufen`. |
| `./firma planpruefer werkzeug-einschalten` | `./firma planpruefer werkzeug-ausschalten` | The plan reviewer gets its tools and is woken by the scheduler. |
| `./firma planpruefer option-b-einschalten` | `./firma planpruefer option-b-ausschalten` | Second way of approving a plan, which requires a passed blind review. |
| `./firma planpruefer k6-einschalten` | `./firma planpruefer k6-ausschalten` | Criteria may be changed on an approved plan after a new review. |
| `./firma planpruefer k6-zwischen-einschalten` | `./firma planpruefer k6-zwischen-ausschalten` | The architect may grant intermediate releases of criterion changes on a story; only together with the row above. |
| `./firma planpruefer ruecknahme-einschalten` | `./firma planpruefer ruecknahme-ausschalten` | The architect may take back a plan approval it granted itself. |
| `./firma zielmittel einschalten <rule>` | `./firma zielmittel ausschalten <rule>` | Goal budget rules: `G-35` raises a used-up budget by the remaining need, `k8-BD` lets the architect raise it up to the cap, `k8-UB` lets the architect move it up to the cap. |
| `./firma zielhalt einschalten` | `./firma zielhalt ausschalten` | The architect may pause and resume goals. |
| `./firma mandatsblock einschalten` | `./firma mandatsblock ausschalten` | A standing order covers only actions that are also listed in the architect's mandate block. This narrows rights. |
| `./firma vollmacht aussen-einschalten` | `./firma vollmacht aussen-ausschalten` | The delegation also covers external steps of every kind except go. |
| `./firma vollmacht beleg-einschalten` | `./firma vollmacht beleg-ausschalten` | Far-reaching actions under delegation need a second voice. This narrows rights. |
| `./firma messlauf-container einschalten` | `./firma messlauf-container ausschalten` | Measurement runs use a fresh container. The architect may also set it, with the founder's word in the chat. |
| `./firma messlauf-fernvergabe einschalten` | `./firma messlauf-fernvergabe ausschalten` | Measurement runs may be given to remote machines. |
| `./firma paketantrag schalter an` | `./firma paketantrag schalter aus` | The architect may move a package linter request through its states. |

## Switches in `laufzeit/konfiguration.json`

Only the founder edits these, except `messlauf_container`, which has its own command above. A key counts as on only when its value is `true`.

<!-- switches: konfiguration -->
| Switch | Shipped | When on |
|---|---|---|
| `konsequenzautomat` | off | Repeated failed iterations of a story lead to fixed consequences, up to blocking it. |
| `fortsetzen_nur_automat` | off | A halted story is no longer resumed by hand; the automaton decides. |
| `staffel_onhold` | off | A story whose escalation ladder runs out is set on hold. |
| `da_n_pruefung` | off | The check for raising a weekly budget under a standing order is active; it also needs the factor `da_n_faktor`. |
| `aussen_ablauf` | off | The platform reacts when an external step is overdue. |
| `aussen_rueckzug` | off | The creator of an external step may withdraw it before work starts. |
| `story_verwerfen` | off | A team product owner may request to discard a never-started story; the unit product owner confirms. |
| `messlauf_container` | off | Same effect as `./firma messlauf-container einschalten`. |
| `verteilung_schwer` | off | Full test runs are started first and run one at a time on the main machine; a release story is only accepted once its green remote results are counter-measured or covered by an own green run. |

## Switches in `plattformen/plattformschalter.json`

Only the founder edits this file. A change takes effect after compiling.

<!-- switches: plattform -->
| Switch | Shipped | Effect |
|---|---|---|
| `wartefrist_auswerten` | on | When on, the scheduler acts on expired waiting periods. |
| `aussen_bediener_architekt` | on | When on, the architect may be named as operator of external steps of the kinds tool, review and probe. |
| `zahl_nur_messlauf_ab` | on | A point in time, shipped as `2027-01-08T00:00:00+00:00`. Number criteria of stories set from then on only take results from a check script. Without the key the rule is off; an invalid value applies it to all. |
| `wartefrist_rolle_wecken` | on | When on, a role named in a waiting period is informed. |
| `vorbereitung_schwelle_b` | on | When on, the cost threshold in `plattformen/schwelle_b.json` applies to preparation steps. |
| `linux_pruefort_verbinden` | off | When on, the connection to a Linux test machine is allowed. |
| `story_neuschnitt_zustimmung` | off | When on, a team product owner may re-cut a story of their team that the consequence automaton has blocked, with a booked consent of the unit product owner to exactly this cut; the old story then ends. The consent is a decision entry whose decision field reads exactly `Zustimmung Neuschnitt <story>, Teile <S-a, S-b>, Stempel <NS-…>`; any later entry by the same owner that names the stamp and whose decision field does not read exactly that form withdraws it. A change to the old story or to a part voids the consent, even if the change is reverted. Only `{"ein": true}` turns it on. |
| `beispielprodukt_ohne_pflicht` | off | Names example products whose stories get no mandatory checks. The organisation product can never be listed. |
| `retro_kaskade` | on: `massnahme_beleg`, `ein`, `lehren_einheit` | An improvement measure is only done with evidence. `ein` adds retrospectives per goal, `lehren_einheit` lets a unit book lessons; see below. |
| `detail_leserechte` | empty | List of agents that may read the detail log. Empty means no agent. |
| `lehren_sperre` | on | A team cannot report its planning as ready while it has overdue lessons from retrospectives. Only `{"ein": false}` turns it off; a missing or invalid value means on. |

### Retrospectives per goal

Retrospectives per goal are shipped on. A team holds a retrospective per stage and per plan, and every goal that is accepted or discarded gets retrospectives of its
own on top: first by the teams, then by the units. Goals that ended before the switch was first turned on, or while it was off again, get none. `lehren_einheit`
lets a unit book lessons in its retrospective. Without `ein`, only the retrospectives per stage and per plan remain.

`ein` and `lehren_einheit` are only ever set together, and only the founder changes them.

1. The shipped entry in `plattformen/plattformschalter.json` is exactly this. `frist_wochenschnitte` stays unset.

   ```json
   "retro_kaskade": {"massnahme_beleg": true, "ein": true, "lehren_einheit": true}
   ```

   A misspelled key or a value that is not `true` or `false` makes the platform ignore the whole entry: no retrospectives per goal, and every lesson deadline is refused
   with `konfiguration_ungueltig`.
2. To turn both off, set `ein` and `lehren_einheit` to `false` in one commit, change the **Shipped** cell of the row `retro_kaskade` above to `on:` followed by
   `massnahme_beleg`, and adapt the tests that expect the shipped state (`internes Dokument`, `plattformen/tests/test_c_k9_retro.py`,
   `plattformen/tests/test_retro_je_ziel.py`).
3. Install that commit with `./firma einspielen --ref <commit> --mensch <founder-id>`, which also compiles. Like every new state of the platform it needs an approval
   first, otherwise it is refused with `zustimmung_fehlt`.

## Gates stored in platform data files

These are set by changing the file, which is a reviewed code change.

<!-- switches: dateien -->
| Switch | Shipped | Effect when on |
|---|---|---|
| `messplan.json:tor` | on | Each story needs a measurement plan. |
| `planlinter.json:tor` | off | The plan linter rejects a plan with findings. |
| `teilfreigabe.json:schalter` | on | A goal request may be released in parts. |
| `zielphase.json:schalter` | off | The goal process for drafting goals is created and followed up. The founder can switch it on later. |
| `tickets_erkennung.json:erkennung` | off | A ticket is created for each test command that cannot be analysed. |
| `tickets_erkennung.json:rechte` | off | A ticket is created for each missing right that no other role covers. |
| `paketlinter_regeln.json:linter` | off | The package linter blocks a go step whose package is not clean. |
| `paketlinter_regeln.json:go_regeln` | on | Creating a go step with a duplicate package is refused. |

The plan linter also has one switch per rule (`R-20`, `P-1`, `P-2`, `P-3`, `P-6`, `B-k13`), all shipped on; they matter only while its gate is on.

## Switches in the model

<!-- switches: modell -->
| Switch | Shipped | Effect when on |
|---|---|---|
| `messregeln` | on | A measurement step needs a criterion, and a mandatory criterion measured by the architect blocks acceptance until it has a result. |

## Rights table

Human decisions are listed in one table in the code (`plattformen/handlung_weg.py`). Each row has an identifier. A row whose actions differ in binding or
delegation appears on more than one line.

- **Binding** `terminal`: without the delegation, the architect's way is refused; the founder acts in the own terminal or, where marked, in the staff session.
  **Binding** `architect`: the architect may also act, within the limits of the action.
- **Staff session**: whether the founder may do it by confirming in the staff agent's interactive session.
- **Delegation**: whether the architect's delegation (`vollmacht`) lifts a `terminal` binding for these actions. Agent runs never get it.

<!-- rights -->
| Row | Binding | Staff session | Delegation | Actions |
|---|---|---|---|---|
| `E16-01a` | architect | yes | no | `planung`, only `freigabe.ablehnen` |
| `E16-01` | terminal | yes | yes | `ziel`, `planung` |
| `E16-02` | terminal | yes | yes | `organisation`, `architekt`, `rahmen`, `regel` |
| `E16-03` | architect | yes | no | `kriterium`, `aktion` |
| `E16-04` | terminal | yes | yes | `plan`, `wochenbudget.setzen`, `kosten`, `budget` |
| `E16-05` | terminal | yes | yes | `ziel.anlegen` |
| `E16-06` | terminal | yes | yes | `ziel.abnehmen` |
| `E16-07` | terminal | yes | yes | `verwerfen.ziel_freigegeben` |
| `E16-07` | architect | yes | no | `verwerfen.story`, `verwerfen.feature` |
| `E16-08` | terminal | yes | yes | `planung.starten` |
| `E16-09` | terminal | yes | yes | `einspielen`, `update` |
| `E16-10` | terminal | yes | yes | `team.einstellen` |
| `E16-11` | terminal | yes | yes | `nachweis.korrektur` |
| `E16-12` | terminal | yes | no | `planung.go-vorab`, `aussen.beginnen.go` |
| `E16-13` | terminal | yes | yes | `dauerauftrag.erteilen`, `dauerauftrag.widerrufen` |
| `E16-14` | architect | yes | no | `aussen.beginnen`, `aussen.abschliessen`, `aussen.ablehnen`, `aussen.widerrufen`, `aussen.ablegen` |
| `E16-15a` | terminal | yes | no | `vollmacht.widerrufen` |
| `E16-15b` | terminal | no | no | `vollmacht.setzen` |
| `E16-16` | architect | yes | no | `story.fortsetzen` |
| `E16-21` | terminal | no | yes | `buendel.uebernehmen` |

Lower-case names without a dot in the column Actions are kinds of release requests (`freigabe.erteilen`, `freigabe.ablehnen`), except `plan`, `kosten`, `einspielen`
and `update`, which are also commands. For the kind `planung`, row `E16-01` covers granting; rejecting it is row `E16-01a`, which the delegation does not reach.

Discarding (`verwerfen`): only an approved goal is bound to the terminal, and the delegation covers only that. Without the delegation, the architect may discard a
story under a standing order or with the founder's word in chat, and a feature with the founder's word in chat or, when the switch `feature_verwerfen_architekt` is
on, under a standing order while its goal is being planned again.

The delegation reaches row `E16-14` only when `./firma vollmacht aussen-einschalten` is on, and then only for `aussen.beginnen`, `aussen.abschliessen` and
`aussen.ablehnen`, never `aussen.widerrufen` or `aussen.ablegen`.

Further entries of the same decision table that are not terminal actions:

<!-- rights: additions -->
| Row | Action | Refusal code |
|---|---|---|
| `E16-17` | `eintrag_aendern` | `aendert_nur_mit_zustimmung` |
| `E16-18` | `arbeitet main vor dem fertigen Bericht` | `etappenlauf_rot` |
| `E16-19` | `arbeitsbaum_lesen` | `rolle_nicht_erlaubt` |
| `E16-20` | `story fortsetzen` | `fortsetzen_ohne_aenderung` |

## What the delegation never covers

The delegation can be revoked at any time (`./firma vollmacht widerrufen`), and only the founder can set it again (`./firma vollmacht setzen`, own terminal). It never
covers: changing or widening the delegation itself; installing a state that changes one of the unbreakable rules; a go step or a go in advance; anything with the
effect of a payment or customer contact; and budget or cost above twice the last value the founder set without the delegation.

## Fixed limits

These are constants, not switches.

<!-- limits -->
| Limit | Value | Meaning |
|---|---|---|
| `FORTSETZEN_MAX` | 2 | How often a team product owner may resume a story halted at the round limit, at its cost cap or without effect. |
| `MAX_RUNDEN` | 4 | Counted rounds of a story before the product owner has to decide. |
