# Layout dati privati sul server

Esempio WSL2:

```text
/srv/lmt/
├── app/                      # repository Git
├── private/generator/
│   ├── Censimento.xlsx
│   ├── config_locale.json
│   ├── rete_pedonale.graphml
│   ├── geocodifica_cache.sqlite
│   └── distanze_pedonali.npz
├── data/
│   ├── generator_runs/
│   ├── documents/
│   ├── exports/
│   └── backups/
└── secrets/.env
```

La directory `private` non deve essere dentro il repository oppure deve restare esclusa da `.gitignore` e dai backup destinati a GitHub.
