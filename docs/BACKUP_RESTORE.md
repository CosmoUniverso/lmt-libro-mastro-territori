# Backup e ripristino

## Backup

Salvare insieme:

- dump PostgreSQL;
- directory documenti;
- configurazione;
- versione applicazione;
- manifest SHA-256.

## Frequenza minima

- dump giornaliero;
- backup documenti giornaliero;
- completo settimanale;
- copia su secondo supporto;
- copia offline periodica.

## Ripristino

1. predisporre WSL2;
2. installare la versione applicativa indicata dal manifest;
3. ripristinare PostgreSQL;
4. ripristinare documenti;
5. verificare hash;
6. avviare;
7. eseguire `mastro doctor`;
8. verificare login, lettura, uscita e rientro in ambiente di prova.

Un backup non è considerato affidabile finché non è stato provato un ripristino.
