# Schedule Tasks

The task list behind [[Project Schedule]]. Each checklist item with a `start::`, `after::` or `milestone::` field shows up on the Gantt chart. Items like this can go in any note in the vault. The heading above an item becomes its project, unless the item sets `project::`.

> These dates are placeholders. Replace them with real ones.

## AERONET
- [x] Phase 1 wrap-up report [start:: 2026-12-01] [due:: 2026-12-12] [id:: aero1]
- [ ] flight_phase definition fix [start:: 2026-12-08] [dur:: 7d] [id:: aero2]
- [ ] BOS SDR receiver setup [after:: aero2] [dur:: 14d] [id:: aero3]
- [ ] Phase 2 kickoff [due:: 2027-01-12] [milestone:: true]
- [ ] Phase 2 ontology extension [start:: 2027-01-12] [dur:: 6w] [id:: aero5]

## CBG Geolocation
- [x] Data collection [start:: 2026-11-28] [dur:: 10d] [id:: cbg1]
- [ ] Model & evaluation [after:: cbg1] [dur:: 15d] [id:: cbg2]
- [ ] Paper draft [after:: cbg2] [dur:: 20d] [id:: cbg3] [crit:: true]
- [ ] Submission [after:: cbg3] [milestone:: true]

## Podcast Brain
- [ ] Transcription pipeline [start:: 2026-12-14] [dur:: 10d] [id:: pod1]
- [ ] Agent digestion prototype [after:: pod1] [dur:: 12d] [id:: pod2]

## Personal Cloud Hub
- [ ] Hardware & network setup [start:: 2026-12-21] [dur:: 5d] [id:: pch1]
- [ ] Service migration [after:: pch1] [dur:: 10d] [id:: pch2]

## Career
- [ ] Interview prep [start:: 2026-12-07] [due:: 2027-01-31] [id:: car1]
- [ ] Applications deadline [due:: 2027-02-01] [milestone:: true] [crit:: true]
- [ ] Spring onsite season [start:: 2027-02-15] [dur:: 6w]
