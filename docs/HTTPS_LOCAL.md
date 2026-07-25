# HTTPS locale

## Perché serve

Le sessioni del pilot usano cookie `Secure` e la PWA/service worker richiede un contesto sicuro. Caddy genera una CA privata e certificati locali senza inviare dati a servizi esterni.

## Configurazione

In `.env`:

```dotenv
SESSION_HTTPS_ONLY=true
LMT_SITE_ADDRESSES=https://lmt.local
LMT_BIND_ADDRESS=0.0.0.0
LMT_APP_BIND_ADDRESS=127.0.0.1
```

Usare un hostname risolvibile dai client. Possibili metodi locali:

- DNS della rete/VPN;
- record DNS interno;
- file `hosts` sui pochi dispositivi autorizzati.

## Esportazione CA

```bash
docker compose --env-file .env -f deploy/compose.yaml \
  cp caddy:/data/caddy/pki/authorities/local/root.crt ./lmt-local-ca.crt
```

## Windows

Da PowerShell amministratore:

```powershell
certutil -addstore -f Root .\lmt-local-ca.crt
```

## macOS

Importare il certificato nel Portachiavi di sistema e impostarlo come attendibile soltanto sui dispositivi amministrati.

## Android e iOS/iPadOS

Installare il certificato come profilo/CA dell'utente secondo le procedure del sistema operativo. Su iOS/iPadOS è necessario anche abilitare esplicitamente la fiducia completa per il certificato radice.

## Rotazione

Se il volume `caddy_data` viene cancellato, Caddy genera una nuova CA. I vecchi client non si fideranno più del server. Il volume deve quindi essere incluso nel piano operativo e la rotazione deve essere pianificata e documentata.

## Regole

- non inviare la chiave privata della CA ai client;
- distribuire soltanto `root.crt`;
- conservare accesso al volume Caddy come materiale sensibile;
- non usare `SESSION_HTTPS_ONLY=false` nel pilot;
- non esporre la porta 8000 alla LAN.
