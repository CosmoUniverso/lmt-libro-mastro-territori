# Dizionario dati sintetico

## `territories`

Catalogo corrente dei territori. `number` è il numero operativo; `source_generation_run_id` identifica il run che lo ha pubblicato.

## `territory_addresses`

Indirizzi del catalogo corrente. `source_key` è derivata da zona, indirizzo e coordinate; non è ancora garantita come identità eterna per la riconciliazione futura.

## `territory_copies`

Due righe per territorio: `physical` e `digital`.

## `assignments`

Episodi di predicazione. La percorrenza conta una riga completata, non il numero di copie collegate.

## `assignment_copies`

Copie comprese nell'assegnazione, con rientro individuale. L'indice univoco condizionale impedisce due assegnazioni aperte per la stessa copia.

## `generation_runs`

Esecuzioni del Generatore o importazioni di output. Stati: `running`, `completed`, `failed`, `skipped`.

## `territory_document_versions`

Metadati delle mappe e tabelle. In v0.4.0 ogni import bootstrap produce versione 1 perché il catalogo viene ricreato; la modalità incrementale userà versioni crescenti.

## `people`

Fratelli assegnatari. Disattivare anziché cancellare quando presenti nello storico.

## `users`, `roles`, `user_roles`, `api_tokens`

Autenticazione e autorizzazione locale.

## `notifications`

Avvisi deduplicati, compresi quelli oltre soglia.

## `audit_events`

Eventi applicativi append-only. La copertura audit è ancora parziale nella baseline.
