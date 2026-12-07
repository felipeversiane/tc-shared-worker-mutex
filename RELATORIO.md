# Modelagem Formal e Verificação de Exclusão Mútua sobre `view[1]`

## 1. Propriedade Analisada e Resultado

**Propriedade:** *"Apenas um worker por vez deve acessar `view[1]` para escrita."*

**Resultado:** **VIOLADA.** O código em `assyncjs/main14.2.js` e `assyncjs/worker14.2.js` **não garante exclusão mútua** no acesso de escrita a `view[1]` entre múltiplos workers.

---

## 2. Arquivos do Projeto

- `assyncjs/main14.2.js` — thread principal que cria o `SharedArrayBuffer`, envia aos 9 workers, incrementa `view[1]`, altera `view[0]` para `1` e chama `Atomics.notify(view, 0)`.
- `assyncjs/worker14.2.js` — código dos workers usando `Atomics.wait(view, 0, 0)`, `Atomics.store(view, 0, 0)`, laço de escrita em `view[1]`, `Atomics.store(view, 0, 1)` e `Atomics.notify(view, 0, 1)`.
- `SharedWorkerMutex.tla` — especificação formal em **TLA+** baseada em estados explícitos e na semântica ECMAScript de `Atomics.wait`/`Atomics.notify`.
- `SharedWorkerMutex.cfg` — arquivo de configuração para o model checker **TLC**.
- `model_checker.py` — verificador exaustivo (BFS) em Python 3 que implementa exatamente a relação de transição de `SharedWorkerMutex.tla` e reproduz os contraexemplos.

---

## 3. Modelagem Formal (Estados Explícitos)

Conforme a especificação ECMAScript, `Atomics.wait(view, 0, 0)` e `Atomics.notify(view, 0, n)` **não são mutexes**: `wait` apenas bloqueia enquanto `view[0] === 0` (retornando imediatamente caso contrário) e `notify` apenas desperta até `n` agentes bloqueados sem conceder posse exclusiva nem reavaliar a condição em memória.

### Estados da Thread Principal (`mainState`)
| Estado | Correspondência em `assyncjs/main14.2.js` |
|---|---|
| `"work"` | Laço `while (x > 0) { view[1] = view[1] + 1; x--; }` (linhas 26–30) |
| `"set_flag"` | `Atomics.store(view, 0, 1)` (linha 31) |
| `"notify"` | `Atomics.notify(view, 0)` (linha 32) |
| `"done"` | Término da sincronização na thread principal |

### Estados de Cada Worker (`wState[w]`)
| Estado | Correspondência em `assyncjs/worker14.2.js` | Semântica |
|---|---|---|
| `"idle"` | Antes da execução de `onmessage` | Worker ainda não tentou avançar |
| `"observing"` | Entrada de `Atomics.wait(view, 0, 0)` (linha 4) | Avalia atomicamente `view[0] = 0` |
| `"blocked"` | Suspenso em `Atomics.wait(view, 0, 0)` | Bloqueado pois observou `view[0] = 0` |
| `"resetting"` | Entre `wait` e `Atomics.store(view, 0, 0)` (linha 5) | Retornou do `wait` ou foi acordado, ainda sem alterar `view[0]` |
| `"writing"` | Laço `view[1] = view[1] - 1` (linhas 8–11) | Acessando `view[1]` para escrita |
| `"restoring"` | Antes de `Atomics.store(view, 0, 1)` (linha 12) | Prestes a sinalizar `view[0] = 1` |
| `"notifying"` | Antes de `Atomics.notify(view, 0, 1)` (linha 13) | Prestes a acordar até 1 worker bloqueado |
| `"done"` | Fim do handler `onmessage` | Execução concluída |

### Invariante Formalizado em TLA+

```tla
Writers == {w \in Workers : wState[w] = "writing"}

MutualExclusion ==
    Cardinality(Writers) <= 1
```

*(Equivalente em lógica de primeira ordem: `\A w1, w2 \in Workers : (wState[w1] = "writing" /\ wState[w2] = "writing") => w1 = w2`.)*

Também é verificado o invariante auxiliar `MainNoOverlap == (mainState = "work") => (Writers = {})`, confirmando que `main` não concorre com workers em `view[1]` — toda violação ocorre entre os próprios workers.

---

## 4. Resultados da Verificação e Contraexemplos

Executando a verificação exaustiva para `Workers = {"w1", "w2"}` (2 workers já bastam para provar violação):

| Configuração | Estados distintos | `TypeOK` | `MainNoOverlap` | `MutualExclusion` |
|---|---:|---|---|---|
| Código original (`MainNotifyAll = TRUE`, `Atomics.notify(view, 0)`) | 151 | OK | OK | **VIOLADO** |
| Variante com `count = 1` (`MainNotifyAll = FALSE`, `Atomics.notify(view, 0, 1)`) | 153 | OK | OK | **VIOLADO** |

### Contraexemplo A — Passagem direta concorrente pelo `Atomics.wait` (8 passos)
Ocorre **em ambas as configurações**, pois `Atomics.wait` e `Atomics.store(view, 0, 0)` não formam uma operação atômica:

1. `MainWork` → `view[1] := 1`
2. `MainSetFlag` → `view[0] := 1`
3. `WorkerStart(w1)` → `w1` em `observing`
4. `WorkerWaitPass(w1)` → observa `view[0] = 1 ≠ 0`, retorna sem bloquear (`w1` em `resetting`)
5. `WorkerStart(w2)` → `w2` em `observing`
6. `WorkerWaitPass(w2)` → observa `view[0] = 1 ≠ 0`, retorna sem bloquear (`w2` em `resetting`)
7. `WorkerResetFlag(w1)` → `view[0] := 0`, `w1` entra em **`writing`**
8. `WorkerResetFlag(w2)` → `view[0] := 0`, `w2` entra em **`writing`** → **Violação (`Writers = {w1, w2}`)**

### Contraexemplo B — Despertar em massa via `Atomics.notify(view, 0)` (9 passos)
Em `assyncjs/main14.2.js` (linha 32), omitir o 3º argumento equivale a `count = +Infinity`:

1. `MainWork` → `view[1] := 1`
2. `WorkerStart(w1)` → `WorkerWaitBlock(w1)` (`w1` bloqueado com `view[0] = 0`)
3. `WorkerStart(w2)` → `WorkerWaitBlock(w2)` (`w2` bloqueado com `view[0] = 0`)
4. `MainSetFlag` → `view[0] := 1`
5. `MainNotify(all)` → acorda **ambos** (`w1` e `w2` em `resetting`)
6. `WorkerResetFlag(w1)` → `w1` entra em **`writing`**
7. `WorkerResetFlag(w2)` → `w2` entra em **`writing`** → **Violação (`Writers = {w1, w2}`)**

### Contraexemplo C — Notificação tardia acordando worker mesmo com `view[0] = 0` (9 passos, `MainNotifyAll = FALSE`)
Mesmo corrigindo `main14.2.js` para `Atomics.notify(view, 0, 1)`:

1. `MainWork` → `MainSetFlag` (`view[0] := 1`, `main` em `notify`)
2. `WorkerStart(w1)` → `WorkerWaitPass(w1)` → `WorkerResetFlag(w1)` (`view[0] := 0`, `w1` em **`writing`**)
3. `WorkerStart(w2)` → `WorkerWaitBlock(w2)` (`w2` observa `view[0] = 0` e bloqueia)
4. `MainNotify(w2)` → `Atomics.notify(view, 0, 1)` acorda `w2` sem rechecar `view[0]` (`w2` em `resetting`)
5. `WorkerResetFlag(w2)` → `w2` entra em **`writing`** enquanto `w1` ainda escreve → **Violação (`Writers = {w1, w2}`)**

---

## 5. Como Executar a Verificação

### Via verificador local em Python
```bash
python3 model_checker.py
```

### Via TLA+ / TLC (TLA+ Toolbox, extensão VS Code ou CLI)
```bash
java -cp tla2tools.jar tlc2.TLC -config SharedWorkerMutex.cfg SharedWorkerMutex.tla
```

---

## 6. Causa Raiz e Correção Conceitual

O protocolo falha porque `Atomics.wait` + `Atomics.store` separa a **verificação** da condição da **aquisição** de exclusividade (e `Atomics.notify` acorda agentes independentemente do valor atual de `view[0]`).

Para garantir exclusão mútua real sobre `view[1]`, é necessário usar uma operação atômica *read-modify-write* em laço (por exemplo, `Atomics.compareExchange`) para adquirir posse antes de entrar na escrita:

```js
// Aquisição de lock (1 = livre, 0 = ocupado):
while (Atomics.compareExchange(view, 0, 1, 0) !== 1) {
    Atomics.wait(view, 0, 0);
}
// Região crítica: apenas um worker por vez escreve em view[1]
let x = 10000;
while (x > 0) {
    view[1] = view[1] - 1;
    x--;
}
// Liberação do lock:
Atomics.store(view, 0, 1);
Atomics.notify(view, 0, 1);
```
