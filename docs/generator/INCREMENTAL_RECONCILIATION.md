# Riconciliazione incrementale futura

## Problema

Dopo l'avvio del libro mastro, un nuovo censimento può:

- aggiungere indirizzi;
- correggere coordinate;
- spostare indirizzi tra territori;
- dividere o unire territori;
- cambiare il numero complessivo dei territori.

I numeri già usati nello storico non possono essere riutilizzati o sostituiti senza una decisione tracciata.

## Strategia prevista

1. importare il nuovo output in un'area di staging;
2. identificare ogni indirizzo con una chiave stabile e regole di alias;
3. confrontare vecchio e nuovo catalogo;
4. classificare invariati, aggiunti, rimossi, spostati, divisi e uniti;
5. calcolare una proposta di corrispondenza tra territori;
6. impedire la pubblicazione con conflitti aperti;
7. richiedere approvazione admin per i casi ambigui;
8. creare nuove versioni documentali senza cambiare assegnazioni storiche;
9. rendere inattivi i territori ritirati anziché cancellarli;
10. conservare report, mapping, hash e audit.

## Gate obbligatori

- zero perdita di storico;
- zero riassegnazione silenziosa di un numero;
- zero copia aperta eliminata;
- rollback completo;
- anteprima differenze;
- approvazione esplicita;
- test su dataset reale anonimizzato o privato;
- backup verificato prima della pubblicazione.
