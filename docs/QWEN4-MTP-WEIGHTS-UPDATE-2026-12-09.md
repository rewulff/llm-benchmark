# Qwen4-35B-A3B-oQ4e-mtp — Update der MTP-Gewichte (Stand 2026-12-09)

**Ziel:** `mlx-community/Qwen4-35B-A3B-oQ4e-mtp` auf dem lokalen omlx (MacBook, M4 Pro 48 GB,
`MBP4P-W-IT-5.local`, omlx 0.8.5 via Homebrew, Port 1235, launchd `sh.brew.omlx`) auf den
Upstream-Stand vom 2026-12-07 bringen.

**Ergebnis der Recherche:** Das Update ist eine reine Gewichts-Aktualisierung des MTP-Kopfes
(2B von 56.8B Parametern). Backbone, N-Gram-Tabelle, Vision-Encoder und Tokenizer bleiben
bit-identisch. Kein omlx-Update ist zwingend erforderlich — omlx 0.8.5 kann die neuen Gewichte
laden (identisches Tensor-Layout, verifiziert).

---

## 1. Was upstream passiert ist

| Quelle | Commit | Datum | Inhalt |
|---|---|---|---|
| `Qwen/Qwen4-35B-A3B` (Basis) | `c93e56b8` | 2026-12-08 | Update MTP weights (1207) |
| `Qwen/Qwen4-35B-A3B` (Basis) | `e45bb952` | 2026-12-07 | Update MTP weights (1207) |
| `mlx-community/Qwen4-35B-A3B-oQ4e-mtp` | `b2ba2a33` | 2026-12-07T13:53Z | Update MTP weights (1207) |

Bemerkung zum Datum: Der Nutzer nannte den **6.12.** — das ist der Tag, an dem auf dem lokalen
Mac die Benchmark-Baseline lief (`job_slug: king-qwen4-oq4e-high-t1-mtp-oc243-run2-*`,
`2026-12-06T13:24Z` ff.). Der **eigentliche Upstream-Commit ist der 7.12.**, Titel
„Update MTP weights (1207)" = 12/07. Beide Termine sind also belegt, sie meinen aber
verschiedene Ereignisse: 06.12. = lokale Baseline, 07.12. = neue Gewichte upstream.

Basis-README (Qwen):
> Update (2026/12/07): The Multi-Token Prediction (MTP) module has been updated to improve
> generation speed; the main model weights remain unchanged, so output quality should be unaffected.

MLX-README (`mlx-community`, neu):
> Updated on 2026-12-07 with the new MTP weights from Qwen/Qwen4-35B-A3B. Only the MTP head
> changed, so outputs stay the same and MTP decoding is faster.

Gleiche Aktualisierung liegt auch für `oQ8e` (`a6ecad02`), `oQ6e` (`d60cd031`), `oQ3e`
(`95e250a4`), `oQ5e`, `oQ4h` (`oQ4h`/`oQ8h` am 07.12. 18:55Z) vor.

## 2. Exakter Datei-Diff (Revision alt → neu)

Verglichen via Hub-Tree-API (OID = LFS-SHA256) und Range-Requests auf Byte-Ebene.

**Geändert (3 Shards + README):**

| Datei | Größe | OID alt | OID neu |
|---|---|---|---|
| `model-00003-of-00007.safetensors` | 5 014 005 763 | `f2421bff…` | `0fda9faa…` |
| `model-00004-of-00007.safetensors` | 5 101 663 561 | `ecd5c967…` | `6463c22d…` |
| `model-00007-of-00007.safetensors` | 4 831 851 600 | `112b8e4f…` | `29afb6d6…` |
| `README.md` | 3 289 | `cfb432c0…` | `77236d91…` |

**Unverändert:** Shards 1, 2, 5, 6, `model.safetensors.index.json`, `config.json`,
`generation_config.json`, `oq_imatrix_report.json`, `tiktoken.model`, alle `*.py`-Tokenizer-Dateien.

**Byte-Probe (je Shard 2 MTP- und 2 Nicht-MTP-Tensoren per HTTP-Range verglichen):**

```
other  IDENTICAL  language_model.model.hyper_connection_mixer.hc_norm.weight
other  IDENTICAL  language_model.model.hyper_connection_mixer.input_mix_weight_down.biases
mtp    CHANGED    mtp.fc_embedding.biases
mtp    CHANGED    mtp.fc_embedding.scales
other  IDENTICAL  language_model.model.layers.30.mlp.switch_mlp.down_proj.biases
other  IDENTICAL  language_model.model.layers.30.mlp.switch_mlp.down_proj.scales
mtp    CHANGED    mtp.layers.0.mlp.switch_mlp.down_proj.biases
mtp    CHANGED    mtp.layers.0.mlp.switch_mlp.down_proj.scales
other  IDENTICAL  language_model.lm_head.biases
other  IDENTICAL  language_model.lm_head.scales
mtp    CHANGED    mtp.hyper_connection_mixer.input_mix_weight_up.biases
mtp    CHANGED    mtp.hyper_connection_mixer.input_mix_weight_up.scales
```

**Layout unverändert:** safetensors-Header der geänderten Shards in beiden Revisionen
byte-gleich (Header-Länge 159 131 in Shard 3, gleicher Tensor-Satz, gleiche
`data_offsets`/Dtype/Shape-Metadaten — 0 Diffs). → **omlx 0.8.5 kann die neuen Gewichte laden,
ein omlx-Update ist nicht Voraussetzung.**

Die 16 MTP-Tensoren in Shard 3, 51 in Shard 4, 9 in Shard 7 = 76 MTP-Tensoren (Index: `mtp.*`).
Ein MTP-Tensor-Set umfasst u. a. `mtp.fc_embedding`, `mtp.fc_hidden`,
`mtp.hyper_connection_mixer`, `mtp.layers.0.attn_hyper_connection`, `mtp.layers.0.mlp.*`,
`mtp.layers.0.self_attn.*`, `mtp.pre_fc_norm_*`.

## 3. Lokaler Ist-Stand

| Punkt | Wert |
|---|---|
| Modellpfad | `/Users/rwu/omlx-test-models/mlx-community/Qwen4-35B-A3B-oQ4e-mtp` |
| Lokale Revision | `1818a053e7a73515b84be7661dd628c4db7e375f` (Upload 04.12.) — **alt** |
| Verifiziert | SHA256 lokal = OID alt (`f2421bff…`, `ecd5c967…`, `112b8e4f…`) |
| Größe | 33 GB (7 Shards, 3260 Tensoren) |
| omlx | 0.8.5 (Homebrew `jundot/omlx/omlx`, Cellar 0.8.3/0.8.4/0.8.5 vorhanden) |
| mlx / mlx-lm / mlx-vlm | 0.32.x / 0.32.3.dev8 / 0.8.1, huggingface_hub 2.6.0 |
| Modell-Settings | `mtp_enabled: true`, `trust_remote_code: true`, `qwen4_ple_ssd_offload: false`, `turboquant_kv_enabled: false`, `temperature 1.0 / top_p 0.95 / top_k 20`, `reasoning_effort: high` |
| Profile | `Qwen4-35B-A3B-oQ4e-mtp:low` (Effort low, seit 05.12.) |
| RAM | 48 GB (M4 Pro), Swap 18.5/19.5 GB belegt → **eng** |
| Disk | 501 GB frei (Peak-Bedarf ~48 GB, s. u.) |
| Adapter im Admin-API | `mtp_compatible: true`, `dflash_compatible: false`, `qwen4_ple_ssd_offload_supported: true` |

**Speicher-Warnung aus dem Serverlog (05.12. 20:02):**
```
Qwen4-Exp PLE forced to SSD for Qwen4-35B-A3B-oQ4e-mtp: resident 37.0GB leaves no room to
serve prompts under the 30.5GB memory ceiling (mmap needs 23.5GB). Decode will be roughly
2.5x slower than a resident load.
```
→ Auf 48 GB läuft Qwen4 nur im **PLE-mmap-Modus** (`resident 36.98 GB` / `mmap 23.54 GB`).
Beim Update muss das Modell **entladen** sein, sonst blockiert die offene Datei den Download.

## 3a. On-the-fly-Wechsel: Machbarkeit (RAM-Engpass!)

**Anforderung:** Das laufende Qwen4 soll weiterarbeiten; der Wechsel auf die neuen
MTP-Gewichte soll ohne Unterbrechung möglich sein, „alles bleibt wie es ist".

### Der harte Engpass: RAM

| Größe | Wert |
|---|---|
| RAM total | 48 GB (M4 Pro) |
| Qwen4 `qwen4_ple_resident_bytes` (volle PLE resident) | 36,98 GB → **passt nicht** |
| Qwen4 `qwen4_ple_mmap_bytes` (PLE auf SSD) | 23,54 GB |
| Real belegt bei laufendem Modell (`actual_size`) | **20,88 GB** (Log: `freed=21.06G`) |
| Swap | 18,56 GB von 19,46 GB belegt (92 %) |
| `model_memory_used` aktuell | 29,0 GiB |

**Zwei Exemplare gleichzeitig sind ausgeschlossen:**
2 × 20,88 GB = 41,76 GB bei 48 GB RAM — bei 92 % belegtem Swap und ohne Reserve für
OS/Apps ist das ein OOM. Bestätigt durch den 507er im Log vom 07.12. 16:13:
`POST /v1/chat/completions → 507: Cannot load Qwen4-35B-A3B…`

→ **Der Wechsel muss sequenziell sein:** altes Modell entladen → neues laden.
Gemessene Kosten aus den Logs:

| Schritt | Dauer | Beleg |
|---|---|---|
| Unload (freed=21.06G) | ~11–14 s | Log 05.12. 20:28:35 → 20:28:46 |
| Load (mmap, PLE auf SSD) | ~10 s | Log 05.12. 20:02:37 → 20:02:46 |
| **Wechsel-Fenster gesamt** | **~25 s** | |

In diesem Fenster ist das Modell nicht verfügbar → laufende Requests laufen in 507.
Deshalb: **Wechsel-Fenster = Request-Pause**, nicht mitten in einem Agent-Lauf.

### Warum der Wechsel trotzdem „on the fly" ist

Die Shards sind **read-only gemappt** (lsof: FD-Modus `r` bzw. `txt`, kein `w`):

```
Python 89698 rwu 26r REG 5000135784 …/Qwen4-35B-A3B-oQ4e-mtp/model-00001-of-00007.safetensors
Python 89698 rwu 30r REG 5014005763 …/Qwen4-35B-A3B-oQ4e-mtp/model-00003-of-00007.safetensors
```

huggingface_hub schreibt via `_chmod_and_move` → `_replace_no_matter_what` (rename).
Ein rename ersetzt den **Verzeichnis-Eintrag**, nicht das Inode. Das laufende Modell
behält sein Mapping auf dem alten Inode → **kein Absturz, kein laufender Request bricht ab.**
Der neue Inhalt wird erst beim nächsten Modell-Load aktiv.

Damit gilt:
- **Download während laufendem Betrieb: unkritisch** (rename ist atomar, das Mapping
  zeigt weiter auf alte Bytes).
- **Wirksam wird der Wechsel erst beim nächsten Load** — also ~25 s Fenster mit
  temporärer Nicht-Verfügbarkeit.

### Der entscheidende Hebel: nur 510 MB statt 14,9 GB

Die Header der geänderten Shards sind zwischen den Revisionen **byte-identisch**
(Shards 3/4/7: `header_bytes_identical=True`, 0 Metadaten-Diffs bei Nicht-MTP-Tensoren).
Damit sind die Byte-Offsets der MTP-Tensoren in beiden Revisionen identisch, und es
genügt, **nur die MTP-Tensorbereiche** zu ersetzen:

| Shard | MTP-Tensoren | MTP-Bytes | Volumen Shard |
|---|---|---|---|
| `model-00003-of-00007` | 16 | 12,2 MB | 5,01 GB |
| `model-00004-of-00007` | 51 | 44,9 MB | 5,10 GB |
| `model-00007-of-00007` | 9 | 453,0 MB | 4,83 GB |
| **Summe** | **76** | **510,1 MB** | **14,95 GB** |

→ **3,4 % des Volumens.** Empirisch verifiziert an Stichproben:
`non-MTP language_model.lm_head.biases → upstream==lokal: True`,
`MTP mtp.hyper_connection_mixer.input_mix_weight_up.biases → upstream==lokal: False`.

#### Beweiskette für den Spleiß (alle Stufen empirisch belegt)

| # | Aussage | Beleg |
|---|---|---|
| 1 | Header der 3 Shards in beiden Revisionen **byte-identisch** | `header_bytes_identical=True` (159 131 / 207 911 / 13 384 B) |
| 2 | **0** Metadaten-Diffs bei Nicht-MTP-Tensoren (alle 1104 + 1489 + 87) | Tensor-Dict-Vergleich alt↔neu |
| 3 | **15/15** Stichproben Nicht-MTP-Tensoren: upstream == lokal | siehe Tabelle unten |
| 4 | MTP-Tensoren: upstream ≠ lokal | 6/6 Stichproben `CHANGED` |
| 5 | Lokale Shards = Upstream-**alt** (exakte SHA256) | `f2421bff…`, `ecd5c967…`, `112b8e4f…` |

Stichprobe Nicht-MTP-Tensoren (upstream-neu vs. lokal, SHA256 über Byte-Range):

```
shard3  language_model.lm_head.biases                      True
shard3  language_model.lm_head.scales                      True
shard3  language_model.lm_head.weight                      True
shard3  language_model.model.embed_tokens.biases           True
shard3  language_model.model.embed_tokens.scales           True
shard4  language_model.model.hyper_connection_mixer.hc...   True  (5 Stichproben)
shard7  language_model.model.layers.30.mlp.switch_mlp...   True  (5 Stichproben)
```

**Konsequenz:** Der lokale Shard + die 510 MB neue MTP-Bytes ergeben byteweise exakt
den neuen Upstream-Shard. Der SHA256-Gegencheck gegen die Upstream-OIDs (Schritt 4
des Ablaufs) ist damit der abschließende Beweis — er prüft das **Gesamtergebnis**,
nicht nur die Teilstücke.

**Konsequenz:** Der Download bricht von 14,9 GB auf ~510 MB zusammen (HTTP-Range-Requests
nur auf die MTP-Bereiche), und es entsteht **kein Zwischenstand mit halben Shards**.
Das ist der Weg, der „alles bleibt wie es ist" erfüllt: laufendes Modell wird nicht
angefasst, keine zweite 33-GB-Kopie, kein 15-GB-Download während akuter Arbeit.

### Variante A2 (empfohlen): Spleiß statt Voll-Download

1. Backup der 3 Shards nach `/private/tmp/delete/` (13,9 GB) — oder Verzicht mit
   Begründung, da `1818a053` auf dem Hub abrufbar bleibt.
2. MTP-Bereiche per HTTP-Range aus der neuen Revision ziehen (510 MB).
3. Neue Shard-Dateien bauen: lokale Datei byteweise kopieren, MTP-Bereiche überschreiben.
4. SHA256 gegen die neuen Upstream-OIDs prüfen → Beweis der Korrektheit.
5. Dateien per rename ersetzen (atomar, laufendes Modell unberührt).
6. Kurzes Wechsel-Fenster (~25 s): Unload → Load → MTP-Head neu initialisiert.
7. Verify-Gate (Abschnitt 5).

Risiko: Schritt 3 ist ein selbstgebautes Werkzeug — FehlerQUELLE. Deshalb ist der
SHA256-Gegencheck gegen die Upstream-OIDs zwingend, nicht optional.

### Variante B: Voll-Download über die Admin-API (bewährt, aber 15 GB)

Der in Abschnitt 4 beschriebene Weg. Sicherer (kein selbstgebautes Tool), aber
14,9 GB Transfer, und der omlx-Downloader ersetzt die Shards einzeln → es entsteht
ein Zwischenstand, in dem Shard 3 neu und Shard 4 alt ist. **Funktional unkritisch**
(das Modell ist in dieser Zeit ohnehin entladen), aber der Download läuft bei
aktivem Betrieb, wenn man das Modell nicht entlädt.

### Was NICHT geht (und warum)

| Variante | Ausschlussgrund |
|---|---|
| Zwei Modelle parallel geladen | 2 × 20,88 GB > 48 GB RAM, Swap 92 % belegt, 507er belegt |
| Modell-Update ohne Reload | Gewichte liegen im Speicher; omlx hat keinen Weight-Hot-Swap (kein Watcher, kein mtime-Trigger) |
| `omlx`-Neustart als Wechsel | Startet den Dienst neu → alle laufenden Requests brechen ab. Schlimmer als ein gezielter Unload/Load |
| DFlash (0.8.6rc1) | Braucht omlx-Update (RC) + 790-MB-Drafter + Issue #6172 (Speicherleck nach Unload). Nicht "on the fly", eigenes Projekt |

## 4. Update-Pfad (verifiziert)

### Weg A — omlx-Admin-API (empfohlen, bereits erprobt)

Der omlx-Downloader kennt die Update-Mechanik (`_update_files`, `_local_state`): er vergleicht
den im Hub-Record gespeicherten **ETag** je Datei und ersetzt nur veraltete Dateien. Lokal
liegen die Records unter
`…/Qwen4-35B-A3B-oQ4e-mtp/.cache/huggingface/download/*.metadata` (3 Zeilen:
commit / etag / timestamp) — Voraussetzung für die Auto-Update-Erkennung ist erfüllt.

**Probe (bereits ausgeführt, erfolgreich):**

```bash
set -a; . ~/.config/omlx/.env; set +a
curl -s -X POST http://127.0.0.1:1235/admin/api/hf/download \
  -H "Authorization: Bearer $OMLX_API_KEY" -H "Content-Type: application/json" \
  -d '{"repo_id":"mlx-community/Qwen4-35B-A3B-oQ4e-mtp","files":["README.md"]}'
```
Ergebnis: `status: completed`, `downloaded_size: 3289`, lokale README jetzt 3289 Bytes,
Record-Commit auf `b2ba2a33` aktualisiert. **Der Weg funktioniert und ist nicht-destruktiv
für die Gewichte** (README wurde nur ersetzt).

**Update-Check (liefert die exakte Dateiliste):**
```bash
curl -s -X POST http://127.0.0.1:1235/admin/api/hf/updates \
  -H "Authorization: Bearer $OMLX_API_KEY" -H "Content-Type: application/json" \
  -d '{"repo_ids":["mlx-community/Qwen4-35B-A3B-oQ4e-mtp"]}'
```
→ `{"files": 4, "size": 14947524213}` = 14,9 GB (3 Shards + README).

### Weg B — hf CLI (Fallback)

```bash
hf download mlx-community/Qwen4-35B-A3B-oQ4e-mtp \
  --revision b2ba2a33a33b9885ec2795ad418bcf54735499d1 \
  --include "model-00003-of-00007.safetensors" \
  --include "model-00004-of-00007.safetensors" \
  --include "model-00007-of-00007.safetensors" \
  --local-dir /Users/rwu/omlx-test-models/mlx-community/Qwen4-35B-A3B-oQ4e-mtp
```
Achtung: `hf` auf PATH ist Version **1.9.0** (brew), omlx nutzt intern huggingface_hub **2.6.0**.
Das 1.9.0 schreibt `.metadata`-Records in einem älteren Format — die Auto-Update-Erkennung
in omlx könnte danach ausfallen. **Weg A bevorzugen.** Bei Weg B die Records kontrollieren.

### Ablauf

> **Reihenfolge wegen RAM:** Das Modell muss **entladen** sein, bevor die Dateien ersetzt
> werden — nicht weil der Download die Dateien braucht (rename ist atomar, das laufende
> Modell bleibt unberührt), sondern weil das **Wechsel-Fenster** ~25 s dauert und in
> dieser Zeit ohne Modell auskommen muss. Wer die Arbeit nicht unterbrechen will,
> entlädt erst in einer Request-Pause.

1. **Modell entladen** (Pflicht — offene Dateien blockieren den Download):
   ```bash
   curl -s -X POST http://127.0.0.1:1235/admin/api/models/Qwen4-35B-A3B-oQ4e-mtp/unload \
     -H "Authorization: Bearer $OMLX_API_KEY"
   ```
   Achtung: `omlx` entlädt beim Download ggf. sein Default-Modell (TTS) neu (Vorfall 01.10.).
2. **Backup** der drei zu ersetzenden Shards nach `/private/tmp/delete/` (Rule „NIE löschen").
   Ein Backup der alten Shards ist 13,9 GB — der einzige echte Rollback-Weg.
   Alternativ: Backup nur der `.metadata`-Records + Revisions-Notiz, weil die alten Shards
   unter `1818a053` auf dem Hub abrufbar bleiben.
3. **Update-Check** (`/admin/api/hf/updates`) → erwartet `files: 4, size: 14947524213`.
4. **Download** der 3 Shards + README über `/admin/api/hf/download` (Weg A).
   Erwartete Dauer: ~15 GB, abhängig von der Bandbreite.
   **Schneller:** Variante A2 (Spleiß, nur 510 MB) aus Abschnitt 3a.
5. **Verifikation** per SHA256 gegen die neuen OIDs:
   ```
   model-00003 → 0fda9faa3bcf485e…
   model-00004 → 6463c22d60f71386…
   model-00007 → 29afb6d6f9b8b9be…
   ```
6. **omlx neu starten** (`brew services restart jundot/omlx/omlx`), damit der MTP-Head neu
   initialisiert wird. Logzeile beim Laden muss erscheinen:
   `Qwen4-Exp Lightning MTP enabled for … (checkpoint layout: mtp.)`
   **Besser für „on the fly":** kein Dienst-Neustart, sondern gezielter Unload/Load
   (~25 s, Rest des Dienstes läuft weiter).
7. **Verify-Gate** (siehe unten).

## 5. Verify-Gate (messtechnisch, nicht nur „startet")

### a) MTP greift überhaupt
```bash
grep "MTP path activated" ~/.omlx/logs/server.log | tail -3
grep "MTP\[" ~/.omlx/logs/server.log | tail -5
```
Erwartet: `MTP[uid] finish=… accept=X/Y (Z%)`. Fehlt die Zeile → MTP läuft nicht.
Häufigste Ursache laut Projekthistorie: `repetition_penalty` ≠ 1.0 (schaltet MTP still ab).
Aktuell ist der Penalty nicht explizit in den Modell-Settings gesetzt (Global-Fallback 1.15
in `settings.json`!) → **vor dem Lauf prüfen bzw. auf 1.0 setzen**.

### b) Acceptance-Rate A/B
Basislinie aus allen vorhandenen Logs (n=2385 MTP-Requests mit Statistik, 01.–09.12.):

| Tag | n | Acceptance | tok/cycle |
|---|---|---|---|
| 01.12. | 518 | 69,5 % | 2,33 |
| 02.12. | 582 | 67,2 % | 2,16 |
| 05.12. | 544 | 74,1 % | 2,19 |
| 06.12. | 420 | 74,1 % | 2,52 |
| 07.12. | 115 | 72,9 % | 2,12 |
| 08.12. | 139 | 70,8 % | 1,96 |
| 09.12. | 67 | 70,6 % | 1,89 |
| **Gesamt** | **2385** | **71,0 %** | — |

Nach dem Update muss die Rate **nicht sinken** — laut Upstream soll die Dekodierung
*schneller* werden, die Acceptance sollte steigen oder gleich bleiben.
(Achtung: die Tiefenverteilung dominiert bei d1 — d1=1289/1662, d2=85/169, d3=5/8.
Hohe Acceptance bei d1 heißt: der MTP-Head arbeitet überwiegend flach. Das ist der
Hebel, an dem die neuen Gewichte ansetzen sollen.)

### c) Durchsatz A/B
Aktuelle beobachtete Werte (Qwen4, Prompt 36k–86k), Median tok/s:

| Tag | alle Requests | nur >2000 Output-Tokens |
|---|---|---|
| 05.12. | 22,6 | 35,9 |
| 06.12. | 40,5 | 55,5 |
| 07.12. | 61,4 | 59,4 |
| 08.12. | 48,9 | 47,0 |
| 09.12. | 55,8 | 55,9 |

Mit neuem MTP-Kopf sollte Decode-Durchsatz steigen (Ziel: höhere tok/s bei gleicher
Prompt-Länge). Achtung: die Tag-Werte schwanken stark mit der Prompt-Länge und der
Anzahl paralleler Requests → **A/B gegen dieselbe Fixture-Menge**, nicht gegen Tageswerte.

### d) Agent-Benchmark A/B gegen die 06.12.-Baseline
Die Baseline liegt unter
`lib/local-llm/benchmark/opencode/models/Qwen4-35B-A3B-oQ4e-mtp/results/2026-12-06-opencode-*.json`
(10 Fixtures, 8 PASS / 2 FAIL):

| Fixture | Status | Dauer | Steps | oracle |
|---|---|---|---|---|
| a2-bugfix | PASS | 12,8 s | 4 | 0 |
| a5-long-edit | FAIL | 109,9 s | 4 | 1 |
| c1-dependent-pipeline | PASS | 99,1 s | 8 | 0 |
| r1-offline-research | PASS | 88,0 s | 8 | 0 |
| v6-ambiguity-probe | PASS | 402,2 s | 11 | 0 |
| v6-architecture-choice | PASS | 96,9 s | 2 | 0 |
| v6-custom-constraint | FAIL | 326,4 s | 3 | 1 |
| v6-debug-unmarked | PASS | 19,2 s | 4 | 0 |
| v6-produktiv-fqdn-bug | PASS | 324,1 s | 12 | 0 |
| v6-quick-nqueens | PASS | 21,2 s | 2 | 0 |

Wiederholung desselben Laufs (gleiche Slugs-Prefix `king-qwen4-oq4e-high-t1-mtp-…`) liefert
den direkten A/B-Vergleich: **Passquote** und **Dauer je Fixture**.
Harness: `lib/local-llm/benchmark/opencode/run-job.sh` (Drift-Gates, Exit-Codes 0–6).

### e) Smoke-Test des Dienstes
```bash
lib/local-llm/run.sh smoke
```
Prüft u. a. `model_listed`, `inference`, `nothink`, `config_presets_servable`.

## 6. Wo der Performance-Gain herkommt (und wo nicht)

Aus 2409 MTP-Zyklen in allen Logs (01.–09.12.) die Tiefenverteilung der Verifikationen:

| Tiefe | Verifikationen | Anteil |
|---|---|---|
| d1 | 533 622 | **83,1 %** |
| d2 | 76 021 | 11,8 % |
| d3 | 17 528 | 2,7 % |
| d4 | 7 320 | 1,1 % |
| d5–d8 | 7 909 | 1,2 % |

**Der MTP-Head arbeitet zu 83 % flach (d1).** Der adaptive Tiefen-Regler
(`mtp_adaptive_max_depth`, Default 3 für Qwen4-Exp) ist *nicht* das Problem — er wählt
korrekt die Tiefen mit dem besten Score. Das Problem ist, dass tiefere Entwürfe selten
akzeptiert werden, also ist der Score für d2/d3 schlecht.

**Genau das ist der Ansatzpunkt der neuen Gewichte:** ein besserer MTP-Head hebt die
Akzeptanz bei d2/d3, der Regler wandert von d1 auf d2/d3, und `tok/cycle` steigt
(aktuell 1,9–2,5). Der Effekt ist **kein anderer Output** — die Verify-Stufe entscheidet
jedes emittierte Token, der Drafter liefert nur Kandidaten. Deshalb: „outputs stay the
same and MTP decoding is faster".

**Was der Wechsel NICHT bringt:**
- Kein besseres Textverhalten, keine bessere Tool-Nutzung, kein anderer Kontext.
- Kein Gewinn aus dem Prefill-Anteil (MTP beschleunigt nur die Generierung — vgl.
  `MTP-SWEEP-thinkingcap-qwen38.md` im Benchmark-Repo).
- Kein Gewinn bei kurzen Antworten (< ~500 Tokens): Der Aufbau des MTP-Heads und der
  Verify-Overhead amortisieren sich erst bei längeren Generierungen.

**Erwartbares Ziel:** Acceptance von 71 % → 75–80 %, tok/cycle von ~1,9 → ~2,3–2,6,
Decode-Durchsatz entsprechend +10–25 % bei agentischen Läufen. Das ist eine **Schätzung
aus der Mechanik**, keine Messung — der Wert ist vor dem Einsatz zu messen (Verify-Gate).

### Alternative ohne jeden Download: Tiefen-Regler justieren

`mtp_fixed_depth` bzw. `mtp_adaptive_max_depth` sind Modell-Settings (PUT
`/admin/api/models/{id}/settings`) und lösen laut `engine_pool.py` einen Engine-Reload
aus, **wenn Lightning MTP aktiv ist**. Ein Test mit `mtp_fixed_depth: 3` (statt adaptiv)
kostet **0 Byte Download** und ist in Sekunden zurückgenommen.

Das ist der **billigste Test auf echten Gain** und sollte **vor** dem Gewichtswechsel
laufen: wenn der Regler bereits an d2/d3-Scores scheitert, weil der Head zu schwach
ist, dann bestätigt der Test die Notwendigkeit des Gewichtswechsels. Umgekehrt, wenn
fixed_depth=3 bereitsAcceptance und tok/cycle deutlich hebt, ist der Gewichtswechsel
vielleicht nicht der Hebel.

> Achtung: der 07.12.-Sweep zeigte bei **dense** Qwen3.8-27B Tiefe 3 als Sweetspot
> (94,9 % Acceptance, 1,53×). Für **Qwen4-35B-A3B (MoE)** gilt das nicht 1:1: bei
> MoE multiplizieren sich die Experten-Reads im Verify — Bandbreiten-Mathematik,
> unabhängig von der omlx-Version. Die Tiefenverteilung oben (83 % d1) ist das
> Qwen4-spezifische Bild.

## 7. Risiken und Nebenwirkungen

1. **Kein omlx-Update nötig** — 0.8.5 lädt die neuen Gewichte (Layout identisch).
   Optional und **getrennt** zu bewerten: omlx **0.8.6rc1** (Release 07.12.) bringt
   DFlash für Qwen4 (`RadixArk/Qwen4-35B-A3B-Dflash2`, 790 MB) mit **+30…44 % Decode**
   gegenüber Lightning MTP — aber:
   - es ist ein **Release Candidate**, kein Stable;
   - omlx-Issue **#6172** (offen): DFlash2 hält >50 GB nach Unload im Speicher;
   - omlx-Issue **#6206** (geschlossen): Qwen4-MTP-„garbage output" auf 0.8.6rc1 — letztlich
     als Nutzer-Konfigurationsfehler aufgelöst (fehlende `auto_map`/Template-Registrierung),
     aber ein Warnsignal für Kombination „0.8.6rc1 + neue Gewichte".
   → Empfehlung: **erst nur die Gewichte aktualisieren, DFlash separat evaluieren.**
2. **`repetition_penalty`**: Global-Fallback 1,15 in `settings.json`. Der Wert ≠ 1,0 schaltet
   den MTP-Pfad in omlx still ab. Vor dem Verify-Gate prüfen.
3. **Speicherdruck**: 48 GB RAM, Swap bereits 18,5/19,5 GB belegt, Qwen4 läuft nur im
   PLE-mmap-Modus. Download + Reload parallel zu einem geladenen Modell → OOM-Risiko.
   → Vor dem Download **entladen**, Swap-Lage prüfen.
4. **Rollback**: alte Shards unter `1818a053` bleiben auf dem Hub abrufbar; der lokale
   Backup-Ort ist `/private/tmp/delete/` (13,9 GB).
5. **Aktive Nutzung**: Qwen4 lief am 09.12. mit 17–19 Requests/h und 1,3 M Prompt-Tokens —
   der Update-Fenster braucht eine ruhige Phase.
6. **`hf` CLI 1.9.0 vs. huggingface_hub 2.6.0**: bei Weg B können die `.metadata`-Records in
   einem Format landen, das omlx nicht mehr als Update-Hinweis liest.

## 8. Offene Punkte / Nacharbeit

- `local-llm/README.md` und `MODELLWAHL.md` nennen Qwen4 noch nicht — nach dem Update
  ergänzen (Modellwahl-Karte, Warnung PLE-mmap auf 48 GB, MTP-Penalty-Falle).
- Die 06.12.-Baseline ist nicht Git-tracked (`.gitignore: lib/local-llm/benchmark/opencode/models/`).
  Für den A/B-Vergleich die neue Baseline explizit ablegen (z. B. im Benchmark-Repo
  `tools/llm-benchmark/results/`), sonst ist der Vergleich nach 2 Wochen nicht mehr prüfbar.
- `Qwen4-35B-A3B-oQ4e-mtp:low`-Profil (Effort low) existiert seit 05.12. und sollte in den
  A/B-Lauf mit einbezogen werden, wenn nur der MTP-Kopf variiert werden soll.

## 9. Quellen

| Quelle | Referenz |
|---|---|
| Upstream-Repo | `mlx-community/Qwen4-35B-A3B-oQ4e-mtp` @ `b2ba2a33a33b9885ec2795ad418bcf54735499d1` |
| Basis-Modell | `Qwen/Qwen4-35B-A3B` @ `c93e56b88723044caa5fb44d752795e41f7a0cc8` |
| omlx-Release | `v0.8.6rc1` (07.12.2026) — DFlash für Qwen4 |
| omlx-Issues | #6172 (offen, DFlash-Leak), #6206 (geschlossen, MTP-Output), #6059 / #5941 (DFlash-Qwen4) |
| Lokaler Stand | `~/.omlx/model_settings.json`, `~/.omlx/model_profiles.json`, `~/.omlx/settings.json` |
| Baseline-Benchmark | `lib/local-llm/benchmark/opencode/models/Qwen4-35B-A3B-oQ4e-mtp/results/2026-12-06-opencode-*.json` |
| Harness | `lib/local-llm/benchmark/opencode/run-job.sh`, `lib/local-llm/run.sh smoke` |

---

## 10. Stage 2/3 executed — results (2026-12-10, post-swap)

*(English section per repo language rule; legacy analysis above kept in German for continuity.)*

**Swap executed** at 02:14-02:18 by `runners/mtp_weights_swap.py` (detached, 90 s quiet guard,
automatic rollback on failure). Sequence: SHA256 re-verify of all 3 staged shards (OK) →
settings PUT `repetition_penalty=1.0` (no reload needed, verified in source) → old shards moved
to `/private/tmp/delete/backup-qwen4-mtp-1818a053/` → staged shards atomically renamed into place
→ `.metadata` updated to rev `b2ba2a33` → unload (117 s, a harness request hit the window and was
aborted) → reload. Post-swap all 3 shards re-hashed: **byte-identical to upstream OIDs**.

**Script verdict was a false alarm:** the smoke request raced the async load (HTTP 400 "still
loading"). The swap itself completed; verification was done manually afterwards.

**PLE regression found and fixed:** after the swap the engine selected *resident* PLE
(33.17 GB) because the adaptive `force_ssd_offload` heuristic no longer saw memory pressure
(fresh unload). Consequence: the prefill memory guard rejected 68k-token prompts
(400, needs ~35.2 GB peak vs ~34.4 GB limit). Fix: pin `qwen4_ple_ssd_offload=true`
(engine signature change, auto-unload) → **mmap mode, 21.2 GB actual**. Verified with a
92,834-token prompt: HTTP 200 (259.9 s incl. cold load; prefill paced by SSD PLE paging).

**MTP acceptance, old vs new weights** (mmap, `repetition_penalty=1.0`, adaptive depth,
same 500-token prompt family; old window 01:20-02:16, new window after 02:26 reload):

| Depth | Old accepted/drafted | Old acc% | New accepted/drafted | New acc% |
|---|---|---|---|---|
| d1 | 11288/14623 | 77.2 | 2126/2937 | 72.4 |
| d2 | 584/1209 | 48.3 | 537/780 | **68.8** |
| d3 | 33/97 | 34.0 | 78/108 | **72.2** |

Aggregate (new, n=3802 drafted): acceptance 71.6 %, tok/cycle **2.01** (old: 1.90), median
77.8 tok/s on a cooled machine (old: 76.6). The upstream claim holds: deep-draft reliability
jumped (d2 +20.5 pp, d3 +38.2 pp), the controller drafts deeper (d2 share 10 % → 23 %), so
aggregate acceptance dips while tok/cycle rises — net throughput slightly up.

**Final live state:** new weights (rev `b2ba2a33`), `mtp_fixed_depth` adaptive,
`repetition_penalty=1.0`, `qwen4_ple_ssd_offload=true` (mmap pinned), 21.2 GB resident.

**Lesson learned:** full download (~15 GB on gigabit) would have been faster than the splice
build (~25 min incl. one failed attempt); the splice paid off only because its artifacts are
now pre-verified and the swap window itself is seconds. Rollback: move the 3 files back from
the backup dir and restore metadata (old rev `1818a053`).

## 11. Takeover notes (2026-12-10, llm-benchmark session `inkling2-mini-eval`)

- **Evidence moved into the repo:** `docs/evidence/qwen4-mtp-swap-2026-12-10/` holds the swap
  report, run log and verification record. The report in `/tmp` was overwritten at 13:10 by a
  `--help` call of `mtp_weights_swap.py`, which ran the live path (no argument parsing; it stopped
  at the missing API key, nothing was changed on the server). The original report was restored
  verbatim from the opencode session database. The script now only starts on no argument or
  `--check`; anything else prints the usage (test `runners/tests/test_mtp_weights_swap.py`).
- **KV-cache estimate in the chat was 4x too high.** Only 10 of the 40 layers keep a classic KV
  cache (omlx log: "40 layers (10 KVCache)"), so BF16 KV is ~20 KB/token, not ~80 KiB: about
  2.6 GB at 131k and 5.2 GB at 262k context; with TurboQuant 4-bit about 0.8 / 1.6 GB.
- **`repetition_penalty` 1.15 global fallback reaches further than Qwen4.** Every model without a
  model-level value inherits it: Inkling-2-Mini (all three builds) still does. All Inkling and Qwen4
  benchmark results up to 2026-12-10 02:16 (German DS suite, king-eval coding suite, OSA n8n
  columns) ran with 1.15, against the Qwen vendor recommendation of 1.0.
- **Confound still open:** the old-vs-new weights acceptance comparison mixes TurboQuant off/6-bit
  (old) with 4-bit (new). Per-depth gains (d2/d3) are too large to come from KV quantisation, the
  d1 drop is not yet attributed.
- **Rollback copy:** the old shards (14 GB) sit in `/private/tmp/delete/backup-qwen4-mtp-1818a053/`;
  macOS may clear `/private/tmp` on reboot, so the rollback is only as durable as that directory.
