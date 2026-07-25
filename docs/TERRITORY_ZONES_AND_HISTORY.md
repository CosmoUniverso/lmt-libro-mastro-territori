# Tag zona e storico dei territori

## Tag zona

Ogni territorio possiede esattamente un tag zona operativo, per esempio:

- `Zona Centro`;
- `Zona Barona`;
- `Zona Gratosoglio`;
- altre zone definite dagli amministratori.

`Zona da definire` è il valore fail-safe usato quando non è ancora disponibile una classificazione attendibile.

Il tag zona è distinto dai tag delle singole assegnazioni. I tag assegnazione descrivono una specifica uscita o campagna; il tag zona descrive invece il territorio corrente.

## Permessi

Solo un amministratore può:

- creare una zona;
- rinominarla;
- archiviarla o riattivarla;
- assegnarla a un territorio.

Una zona assegnata ad almeno un territorio non può essere archiviata finché i territori non vengono riassegnati. Ogni modifica viene registrata nell'audit.

Pagina web:

```text
/admin/territory-zones
```

## Import dal Generatore

Durante il `bootstrap_reset`, LMT analizza il campo `Zona` degli indirizzi di ogni territorio e assegna deterministicamente il valore più frequente. Se il valore sorgente è `Nord`, il tag operativo diventa `Zona Nord`.

In caso di parità viene scelta la denominazione alfabeticamente precedente, così l'import resta deterministico. Se nessun indirizzo contiene una zona, viene assegnato `Zona da definire`.

Dopo l'inizio operativo il Generatore non può eseguire un reset distruttivo: il futuro riconciliatore incrementale dovrà conservare sia lo storico sia le assegnazioni amministrative delle zone.

## Storico completo

Ogni assegnazione resta una riga permanente dello storico del territorio e conserva:

- fratello assegnatario;
- data e ora di uscita;
- data e ora di rientro;
- supporto fisico, digitale o entrambi;
- campagna e tag dell'assegnazione;
- note;
- stato aperto o completato.

La pagina del territorio mostra inizialmente gli ultimi tre movimenti. Tutti i movimenti precedenti sono presenti nella stessa pagina dentro una sezione espandibile. Non esiste un limite applicativo al numero di righe archiviate.

La modifica del tag zona non cancella né riscrive lo storico.

## Visibilità

Tutti gli utenti autenticati possono consultare lo storico. Soltanto `admin` e `territory_department` possono vedere:

- mappa;
- coordinate;
- indirizzi completi;
- file XLSX territoriali.

## API

```text
GET   /api/v1/territories/{id}/history
GET   /api/v1/territory-zones
POST  /api/v1/territory-zones
PATCH /api/v1/territory-zones/{id}
PATCH /api/v1/territories/{id}/zone
```

Le operazioni di scrittura richiedono il ruolo `admin`.

## CLI

```bash
python -m app.cli zone list
python -m app.cli zone list --all
python -m app.cli zone add "Zona Barona"
python -m app.cli zone rename UUID "Zona Barona Sud"
python -m app.cli zone set-active UUID --inactive
python -m app.cli zone assign 57 UUID
```
