# Backup e ripristino

## Contenuto

Un backup LMT deve includere nello stesso insieme logico:

- dump PostgreSQL;
- directory dati (`LMT_DATA_PATH`);
- commit Git e versione applicazione;
- manifest SHA-256;
- copia controllata della configurazione senza divulgare i segreti;
- volume Caddy, inclusa la chiave privata della CA locale.

Il backup contiene anche la CA privata Caddy ed è quindi materiale sensibile. I file sorgente del Generatore devono avere un backup separato e cifrato.

## Creazione

Con lo stack attivo:

```bash
./scripts/backup.sh
```

Lo script produce una directory timestampata contenente:

```text
database.dump
data.tar.gz
caddy-data.tar.gz
git-commit.txt
app-version.txt
SHA256SUMS
```

## Frequenza minima

- dump giornaliero;
- backup documenti giornaliero;
- completo settimanale;
- copia su secondo supporto;
- copia offline periodica;
- verifica automatica degli hash.

## Ripristino

Il comando è distruttivo e richiede conferma esplicita:

```bash
CONFIRM_RESTORE=RESTORE ./scripts/restore.sh /srv/lmt/backups/20260725T120000Z
```

Procedura raccomandata:

1. provare prima su un ambiente isolato;
2. verificare `SHA256SUMS`;
3. arrestare l'uso dell'app;
4. eseguire il ripristino;
5. eseguire `mastro doctor`;
6. verificare login, territori, documenti e storico;
7. eseguire una prova controllata di uscita/rientro;
8. registrare data, responsabile ed esito.

## Regola di affidabilità

Un backup non è considerato affidabile finché non è stato ripristinato con successo almeno in un ambiente di prova.
